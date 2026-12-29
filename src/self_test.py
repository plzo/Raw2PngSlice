"""Frozen/source smoke test. All generated data stays in the requested directory."""
import json
import sys
import time
import traceback
from pathlib import Path

import numpy as np
from PIL import Image, ImageGrab


def run(destination: Path):
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    report = {"frozen": bool(getattr(sys, "frozen", False)), "checks": []}
    root = None
    try:
        import tkinter as tk
        from gui import ConverterApp
        from raw_to_png import ConversionCancelled, convert
        volume = np.arange(60, dtype=np.uint8).reshape(3, 4, 5)
        raw = destination / "测试体数据[5x4x3].raw"
        volume.tofile(raw)
        for axis, size in (("z", 3), ("y", 4), ("x", 5)):
            out, count = convert(raw, destination / axis, None, None, axis, None, None, None, 1, None, False)
            assert count == size
            for i in range(size):
                expected = {"z": lambda: volume[i], "y": lambda: volume[:, i, :], "x": lambda: volume[:, :, i].T}[axis]()
                with Image.open(out / f"{axis}_{i:04d}.png") as image:
                    np.testing.assert_array_equal(np.asarray(image), expected)
            report["checks"].append(f"{axis} axis pixels")
        completed = []
        try:
            convert(raw, destination / "cancel", None, None, "z", None, None, None, 1, None, False,
                    progress=lambda *args: completed.append(args[0]), should_cancel=lambda: bool(completed))
            raise AssertionError("cancellation was ignored")
        except ConversionCancelled as exc:
            assert exc.count == 1
        report["checks"].append("cancellation retains PNG")
        root = tk.Tk()
        app = ConverterApp(root)
        errors = []
        # Dialogs become test failures so an error cannot hang unattended validation.
        from tkinter import messagebox
        original_error = messagebox.showerror
        messagebox.showerror = lambda title, text, **kwargs: errors.append(f"{title}: {text}")
        try:
            app.raw_file.set(str(raw))
            app.output_dir.set(str(destination / "gui_export"))
            app._read_dims()
            app._preview()
            root.update()
            assert app.preview_image is not None and app.preview_image.size == (5, 4)
            report["checks"].append("Tk / ImageTk preview")
            app._start()
            deadline = time.monotonic() + 20
            while app.running and time.monotonic() < deadline:
                root.update()
                time.sleep(0.02)
            assert not app.running and not errors, errors
            assert len(list((destination / "gui_export").glob("*.png"))) == 3
            assert str(app.open_button["state"]) == "normal"
            assert all(not w.instate(["disabled"]) for w in app.inputs)
            report["checks"].append("GUI worker / completion / button states")
            original_confirm = messagebox.askyesno
            messagebox.askyesno = lambda *args, **kwargs: False
            try:
                app._start()
                assert not app.running
            finally:
                messagebox.askyesno = original_confirm
            report["checks"].append("GUI overwrite refusal")
            # Render a useful synthetic preview for the screenshot, not private input data.
            z, y, x = np.ogrid[:5, :180, :240]
            image = ((x - 120)**2 / 85**2 + (y - 90)**2 / 65**2)
            demo = np.broadcast_to(np.where(image < 1, 60 + x * .55 + y * .25 + z * 9, 12), (5, 180, 240)).astype(np.uint8).copy()
            demo_file = destination / "预览样例[240x180x5].raw"
            demo.tofile(demo_file)
            app.raw_file.set(str(demo_file))
            app._read_dims()
            app.preview_index.set("2")
            app._preview()
            root.update()
            assert not errors, errors
            # On shorter displays, the left parameter panel must remain scrollable.
            root.geometry("960x730")
            root.update()
            assert app.start_button.winfo_rooty() + app.start_button.winfo_height() <= root.winfo_rooty() + root.winfo_height()
            app.viewport.yview_moveto(1)
            root.update()
            assert app.viewport.yview()[1] >= 0.999
            report["checks"].append("960x730 layout / parameter scrolling")
            root.geometry(f"{min(1140, root.winfo_screenwidth() - 60)}x{min(940, root.winfo_screenheight() - 80)}")
            app.viewport.yview_moveto(0)
            root.update()
            root.deiconify()
            root.lift()
            root.update()
            time.sleep(0.2)
            # Capture this window explicitly; never capture unrelated desktop contents.
            import ctypes
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            user32.GetAncestor.restype = ctypes.c_void_p
            hwnd = user32.GetAncestor(root.winfo_id(), 2)
            ImageGrab.grab(window=hwnd).save(destination / "界面预览.png")
            report["window"] = [root.winfo_width(), root.winfo_height()]
            report["checks"].append("window render / screenshot")
        finally:
            messagebox.showerror = original_error
        report["ok"] = True
    except Exception:
        report["ok"] = False
        report["error"] = traceback.format_exc()
    finally:
        if root is not None:
            root.destroy()
        (destination / "验证结果.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if not report["ok"]:
        raise SystemExit(1)
