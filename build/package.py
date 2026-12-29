"""Windows x64 packaging. Generated files stay below local-only/."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import unittest
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "local-only"
WORK = LOCAL / "build"
REPORTS = LOCAL / "validation"
OUTPUT = LOCAL / "release"
PAYLOAD = OUTPUT / "app"
SRC = ROOT / "src"
NAME = "RAW转PNG切片工具"
VERSION = "2.1.0"
EXE = f"{NAME}.exe"
NSIS_SHA256 = "c7d27f780ddb6cffb4730138cd1591e841f4b7edb155856901cdf5f214394fa1"


def remove_generated(path: Path):
    if not path.resolve().is_relative_to(LOCAL.resolve()) or path.resolve() == LOCAL.resolve():
        raise ValueError(f"拒绝清理 local-only 之外的路径：{path}")
    for attempt in range(10):
        try:
            if path.is_file() or path.is_symlink():
                path.unlink()
            elif path.exists():
                shutil.rmtree(path)
            return
        except PermissionError:
            if attempt == 9:
                raise
            # Frozen runtime / virus scanner handles can outlive process exit briefly.
            time.sleep(0.3 * (attempt + 1))


def command(args, **kwargs):
    print("运行：", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), check=True, cwd=ROOT, **kwargs)


def digest(path: Path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def smoke(exe: Path, destination: Path):
    remove_generated(destination)
    destination.mkdir(parents=True)
    env = os.environ.copy()
    env["PATH"] = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32")
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    command([exe, "--self-test", destination], env=env, timeout=90)
    result = json.loads((destination / "验证结果.json").read_text(encoding="utf-8"))
    if not result.get("ok"):
        raise RuntimeError(result)
    return result


def copy_licenses(target: Path):
    target.mkdir()
    for distribution in ("numpy", "Pillow", "pyinstaller"):
        dist = importlib.metadata.distribution(distribution)
        for item in dist.files or []:
            if ".dist-info/" in str(item).replace("\\", "/") and any(x in item.name.lower() for x in ("license", "copying")):
                shutil.copy2(dist.locate_file(item), target / f"{distribution}_{item.name}")
    bases = list(dict.fromkeys((Path(sys.base_prefix), Path(sys.prefix))))
    for base in bases:
        candidates = [base / "LICENSE.txt", base / "LICENSE_PYTHON.txt"]
        match = next((p for p in candidates if p.is_file()), None)
        if match:
            shutil.copy2(match, target / "Python_LICENSE.txt")
            break
    else:
        raise FileNotFoundError("缺少 Python 许可文件")
    for name in ("tcl8.6", "tk8.6"):
        candidates = []
        for base in bases:
            candidates += [base / "Library/lib" / name / "license.terms", base / "tcl" / name / "license.terms"]
            candidates += sorted((base / "pkgs").glob(f"tk-*/info/licenses/{name}*/license.terms"))
        match = next((p for p in candidates if p.is_file()), None)
        if match is None:
            raise FileNotFoundError(f"缺少 {name} 许可文件")
        shutil.copy2(match, target / f"{name}_license.terms")


def fingerprint():
    paths = sorted([*SRC.rglob("*.py"), * (ROOT / "assets").glob("*"),
                    * (ROOT / "tests").glob("*.py"), ROOT / "docs/使用说明.md",
                    ROOT / "build/requirements.txt", Path(__file__)])
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in paths if p.is_file()}


def prepare(reuse=False):
    previous = REPORTS / "runtime.json"
    if reuse and previous.is_file() and (PAYLOAD / EXE).is_file():
        data = json.loads(previous.read_text(encoding="utf-8"))
        if data.get("source_hashes") == fingerprint() and data.get("payload_hashes") == file_hashes(PAYLOAD):
            print("复用已验证且源码、依赖清单、运行文件均未改变的运行包。", flush=True)
            return data
    WORK.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    os.environ["PYTHONPATH"] = str(SRC)
    sys.path.insert(0, str(SRC))
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    count = suite.countTestCases()
    if count == 0 or not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise RuntimeError("源码回归测试失败或未发现测试")
    command([sys.executable, SRC / "gui.py", "--self-test", REPORTS / "source"], timeout=90)
    for path in (WORK / "dist", WORK / "pyinstaller", WORK / "stage"):
        remove_generated(path)
    command([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--noupx",
             "--name", NAME, "--paths", SRC, "--distpath", WORK / "dist", "--workpath", WORK / "pyinstaller",
             "--specpath", WORK, "--icon", ROOT / "assets/app.ico", "--add-data", f"{ROOT / 'assets'};assets",
             SRC / "gui.py"])
    stage = WORK / "stage"
    shutil.copytree(WORK / "dist" / NAME, stage)
    shutil.copy2(ROOT / "docs/使用说明.md", stage / "使用说明.md")
    copy_licenses(stage / "开源许可")
    frozen = smoke(stage / EXE, REPORTS / "frozen")
    remove_generated(PAYLOAD)
    # Windows scanners may briefly keep handles open after the frozen self-test.
    shutil.copytree(stage, PAYLOAD)
    remove_generated(stage)
    data = {"version": VERSION, "platform": platform.platform(), "python": platform.python_version(),
            "dependencies": {d: importlib.metadata.version(d) for d in ("numpy", "Pillow", "PyInstaller")},
            "unit_tests": count, "frozen_runtime": frozen, "source_hashes": fingerprint(),
            "payload_hashes": file_hashes(PAYLOAD),
            "boundary": "本机 Windows 10 x64；未验证其他电脑或其他 Windows 版本。"}
    write_json(previous, data)
    for path in (WORK / "dist", WORK / "pyinstaller", WORK / f"{NAME}.spec"):
        remove_generated(path)
    return data


def file_hashes(folder):
    return {p.relative_to(folder).as_posix(): digest(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def portable():
    stage = WORK / "portable"
    remove_generated(stage)
    shutil.copytree(PAYLOAD, stage)
    # Windows PowerShell 5.1 requires BOM for Chinese text in UTF-8 scripts.
    text = (ROOT / "build/portable-update.ps1").read_text(encoding="utf-8-sig")
    (stage / "update-portable.ps1").write_text(text, encoding="utf-8-sig")
    (stage / "安装或更新.cmd").write_text('@echo off\r\ncd /d "%~dp0"\r\npowershell.exe -NoProfile -File "%~dp0update-portable.ps1"\r\n', encoding="ascii")
    archive = OUTPUT / f"{NAME}-{VERSION}-便携版.zip"
    pending = WORK / "portable.pending.zip"
    with zipfile.ZipFile(pending, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(stage).as_posix())
    extracted = WORK / "portable-extracted"
    remove_generated(extracted)
    with zipfile.ZipFile(pending) as zf:
        if zf.testzip():
            raise RuntimeError("便携 ZIP CRC 错误")
        zf.extractall(extracted)
    if file_hashes(stage) != file_hashes(extracted):
        raise RuntimeError("ZIP 解压文件校验不一致")
    result = smoke(extracted / EXE, REPORTS / "portable-runtime")
    pending.replace(archive)
    write_json(REPORTS / "portable.json", {"archive": archive.name, "sha256": digest(archive), "runtime": result,
                                         "file_count": len(file_hashes(stage)),
                                         "update_helper": "已打包；另见 helper-validation.json 的实测范围"})
    remove_generated(stage)
    remove_generated(extracted)
    return archive


def get_nsis():
    override = os.environ.get("NSIS_EXE")
    candidates = [Path(override)] if override else []
    candidates += [LOCAL / "tools/nsis-3.11/nsis-3.11/makensis.exe"]
    installed = shutil.which("makensis")
    if installed:
        candidates.append(Path(installed))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    download = LOCAL / "tools/download-nsis-3.11"
    target = LOCAL / "tools/nsis-3.11"
    if download.exists() or target.exists():
        raise RuntimeError("NSIS 工具目录不完整；请检查 local-only/tools，或设置 NSIS_EXE")
    download.mkdir(parents=True)
    target.mkdir(parents=True)
    archive = download / "nsis-3.11.zip"
    urllib.request.urlretrieve("https://downloads.sourceforge.net/project/nsis/NSIS%203/3.11/nsis-3.11.zip", archive)
    if digest(archive) != NSIS_SHA256:
        raise RuntimeError("NSIS 下载 SHA256 不匹配，未执行下载内容")
    with zipfile.ZipFile(archive) as zf:
        if any(not (target / n).resolve().is_relative_to(target.resolve()) for n in zf.namelist()):
            raise RuntimeError("NSIS ZIP 含不安全路径")
        if zf.testzip():
            raise RuntimeError("NSIS ZIP CRC 错误")
        zf.extractall(target)
    return target / "nsis-3.11/makensis.exe"


def installer():
    compiler = get_nsis()
    pending = WORK / "setup.pending.exe"
    delete_include = WORK / "uninstall-files.nsh"
    lines = []
    for p in sorted(PAYLOAD.rglob("*")):
        if p.is_file():
            lines.append(f'  Delete "$INSTDIR\\{str(p.relative_to(PAYLOAD))}"')
    for p in sorted((p for p in PAYLOAD.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        lines.append(f'  RMDir "$INSTDIR\\{str(p.relative_to(PAYLOAD))}"')
    delete_include.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    command([compiler, "/V3", "/INPUTCHARSET", "UTF8", f"/DAPP_VERSION={VERSION}",
             f"/DOUTPUT_EXE={pending}", f"/DPROJECT_ROOT={ROOT}", f"/DPAYLOAD={PAYLOAD}",
             f"/DDELETE_INCLUDE={delete_include}", ROOT / "build/installer.nsi"])
    archive = OUTPUT / f"{NAME}-{VERSION}-安装版.exe"
    pending.replace(archive)
    write_json(REPORTS / "installer-build.json", {"installer": archive.name, "sha256": digest(archive),
                                                "compiler": str(compiler), "runtime_validation": "见 runtime.json",
                                                "installation_validation": "见 installer-validation.json（如存在）"})
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("portable", "installer"))
    parser.add_argument("--reuse", action="store_true")
    args = parser.parse_args()
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64") or sys.maxsize <= 2**32:
        raise SystemExit("需要 Windows x64 与 64 位 Python（含 Tkinter）")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["PYTHONUTF8"] = "1"
    sys.dont_write_bytecode = True
    prepare(args.reuse)
    artifact = portable() if args.kind == "portable" else installer()
    packages = sorted([*OUTPUT.glob("*.zip"), *OUTPUT.glob("*.exe")])
    (OUTPUT / "SHA256.txt").write_text("".join(f"{digest(p)}  {p.name}\n" for p in packages), encoding="utf-8")
    print(f"完成：{artifact}\nSHA256：{digest(artifact)}", flush=True)


if __name__ == "__main__":
    main()
