"""Isolated install/upgrade/uninstall validation; never uses real install keys."""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import time
import winreg
import zipfile
from ctypes import wintypes
from pathlib import Path

from package import EXE, LOCAL, NAME, OUTPUT, PAYLOAD, REPORTS, VERSION, digest, file_hashes, remove_generated, smoke, write_json

INSTALL_KEY = r"Software\Raw2PngSlice-PackagingTest"
PORTABLE_KEY = r"Software\Raw2PngSlicePortable-PackagingTest"
VIEW = winreg.KEY_WOW64_64KEY


def value(key, name):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | VIEW) as handle:
        return winreg.QueryValueEx(handle, name)[0]


def absent(key):
    try:
        value(key, "InstallDir")
    except FileNotFoundError:
        return
    raise RuntimeError(f"测试键已存在，为避免覆盖而终止：{key}")


def run(args, timeout=120):
    print("验证运行：", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), check=True, timeout=timeout, cwd=LOCAL)


def verify_payload(target):
    for relative, expected in file_hashes(PAYLOAD).items():
        assert digest(target / relative) == expected, relative


def wizard(exe, target):
    """Drive the real NSIS welcome/directory/install/finish buttons and capture it."""
    from PIL import ImageGrab
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback, wintypes.LPARAM]
    user32.EnumChildWindows.argtypes = [wintypes.HWND, callback, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowEnabled.argtypes = [wintypes.HWND]
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    process = subprocess.Popen([str(exe), "/TESTMODE", f"/D={target}"], cwd=LOCAL)
    deadline = time.monotonic() + 90
    pages, last_click = [], 0.0
    ready_since = {}
    try:
        while process.poll() is None and time.monotonic() < deadline:
            windows = []
            @callback
            def top(hwnd, _):
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value == process.pid and user32.IsWindowVisible(hwnd):
                    windows.append(hwnd)
                return True
            user32.EnumWindows(top, 0)
            for hwnd in windows:
                buttons = []
                @callback
                def child(control, _):
                    text = ctypes.create_unicode_buffer(512)
                    user32.GetWindowTextW(control, text, len(text))
                    cls = ctypes.create_unicode_buffer(64)
                    user32.GetClassNameW(control, cls, len(cls))
                    if cls.value == "Button" and user32.IsWindowVisible(control) and user32.IsWindowEnabled(control):
                        buttons.append((control, text.value))
                    return True
                user32.EnumChildWindows(hwnd, child, 0)
                for control, text in buttons:
                    clean = text.replace("&", "")
                    if any(word in clean for word in ("下一步", "安装", "完成")) and len(clean) < 20:
                        now = time.monotonic()
                        first_seen = ready_since.setdefault((int(hwnd), clean), now)
                        # The button can appear before NSIS finishes painting the page.
                        if now - last_click < 1.0 or now - first_seen < 0.6:
                            continue
                        if clean not in pages:
                            ImageGrab.grab(window=hwnd).save(REPORTS / f"安装向导-{len(pages) + 1}.png")
                            pages.append(clean)
                        user32.SendMessageW(control, 0x00F5, 0, 0)  # BM_CLICK
                        last_click = time.monotonic()
                        break
            time.sleep(0.1)
        if process.poll() is None:
            raise TimeoutError("安装向导未在期限内完成")
        assert process.returncode == 0, process.returncode
        assert len(pages) >= 3, pages
        return pages
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def validate_installer():
    absent(INSTALL_KEY)
    target = LOCAL / "validation/installer-target"
    remove_generated(target)
    exe = OUTPUT / f"{NAME}-{VERSION}-安装版.exe"
    report = {"installer": exe.name, "sha256": digest(exe), "ok": False, "checks": []}
    try:
        report["wizard_pages"] = wizard(exe, target)
        assert Path(value(INSTALL_KEY, "InstallDir")) == target
        verify_payload(target)
        assert (target / f"测试快捷方式/{NAME}.lnk").is_file()
        report["checks"].append("real wizard / selected directory / shortcuts / payload hashes")
        sentinel = target / "保留用户文件.png"
        sentinel.write_bytes(b"user-owned sentinel: keep on upgrade and uninstall")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INSTALL_KEY, 0, winreg.KEY_SET_VALUE | VIEW) as handle:
            winreg.SetValueEx(handle, "Version", 0, winreg.REG_SZ, "2.0.0")
        (target / EXE).write_bytes(b"old executable placeholder")
        run([exe, "/S", "/TESTMODE"])
        assert value(INSTALL_KEY, "Version") == VERSION
        assert Path(value(INSTALL_KEY, "InstallDir")) == target
        verify_payload(target)
        assert sentinel.read_bytes().startswith(b"user-owned")
        report["checks"].append("upgrade follows registered directory / restores executable / preserves user file")
        report["runtime"] = smoke(target / EXE, REPORTS / "installed-runtime")
        run([target / "卸载.exe", "/S", f"_?={target}"])
        assert not (target / EXE).exists()
        assert not (target / "_internal").exists()
        assert sentinel.exists()
        absent(INSTALL_KEY)
        report["checks"].append("uninstall removes owned payload and registry / preserves user file")
        report["ok"] = True
    finally:
        write_json(REPORTS / "installer-validation.json", report)
    remove_generated(target)


def validate_portable():
    absent(PORTABLE_KEY)
    source = REPORTS / "helper-source"
    target = REPORTS / "helper-target"
    remove_generated(source)
    remove_generated(target)
    archive = OUTPUT / f"{NAME}-{VERSION}-便携版.zip"
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(source)
    script = source / "update-portable.ps1"
    report = {"archive": archive.name, "sha256": digest(archive), "ok": False, "checks": []}
    try:
        run(["powershell.exe", "-NoProfile", "-File", script, "-Silent", "-TestMode", "-TargetDirectory", target])
        assert Path(value(PORTABLE_KEY, "InstallDir")) == target
        verify_payload(target)
        assert (target / f"测试快捷方式/{NAME}.lnk").is_file()
        report["checks"].append("portable deployment / shortcuts / payload hashes")
        sentinel = target / "用户文件.raw"
        sentinel.write_bytes(b"keep-me")
        (target / EXE).write_bytes(b"old executable placeholder")
        run(["powershell.exe", "-NoProfile", "-File", script, "-Silent", "-TestMode"])
        assert Path(value(PORTABLE_KEY, "InstallDir")) == target
        verify_payload(target)
        assert sentinel.read_bytes() == b"keep-me"
        report["checks"].append("portable update follows remembered directory / restores executable / preserves user file")
        report["runtime"] = smoke(target / EXE, REPORTS / "helper-runtime")
        report["ok"] = True
    finally:
        write_json(REPORTS / "helper-validation.json", report)
        try:
            winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, PORTABLE_KEY, VIEW)
        except FileNotFoundError:
            pass
    remove_generated(source)
    remove_generated(target)


if __name__ == "__main__":
    validate_installer()
    validate_portable()
    print("安装向导、原目录升级、安全卸载及便携更新验证全部通过。", flush=True)
