"""中文 RAW 切片工作台。"""
from __future__ import annotations

import math
import os
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import numpy as np
from PIL import Image, ImageTk
from raw_to_png import (ConversionCancelled, choose_indexes, convert, get_plane,
                        inspect_volume, parse_dims_from_name, parse_index_list, scale_to_uint8)

VERSION = "2.1.0"
BG, CARD, INK, MUTED, ACCENT = "#f1f5f9", "#ffffff", "#172b45", "#60748c", "#2563eb"


class ConverterApp(ttk.Frame):
    def __init__(self, master: tk.Tk):
        super().__init__(master, padding=16)
        self.master = master
        self.events = queue.Queue()
        self.cancel_event = threading.Event()
        self.running = self.close_pending = False
        self.last_output = None
        self.photo = self.preview_image = None
        self.inputs = []
        for name in ("raw_file", "output_dir", "width", "height", "depth", "indexes", "start", "stop", "window_low", "window_high"):
            setattr(self, name, tk.StringVar())
        self.dtype = tk.StringVar(value="自动")
        self.axis = tk.StringVar(value="z · XY 平面")
        self.step = tk.StringVar(value="1")
        self.preview_index = tk.StringVar(value="0")
        self.invert = tk.BooleanVar()
        self.status = tk.StringVar(value="准备就绪 · 选择 RAW 文件开始")
        self.counter = tk.StringVar(value="0 / 0")
        self.summary = tk.StringVar(value="尚未载入体数据")
        self.preview_caption = tk.StringVar(value="预览与导出使用相同的灰度设置")
        self.file_hint = tk.StringVar(value="支持无文件头 RAW · 文件名含 [宽x高x深度] 时自动填入尺寸")
        self._build()
        self.poll_id = self.after(80, self._poll_events)
        self.master.protocol("WM_DELETE_WINDOW", self._close)

    def _build(self):
        self.master.title(f"RAW 转 PNG 切片工具  {VERSION}")
        resource_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        try:
            self.master.iconbitmap(default=str(resource_root / "assets" / "app.ico"))
        except tk.TclError:
            pass  # 缺少图标或当前平台不支持 ICO 时仍可正常使用。
        sw, sh = self.master.winfo_screenwidth(), self.master.winfo_screenheight()
        self.master.geometry(f"{min(1140, sw - 60)}x{min(940, sh - 80)}")
        self.master.minsize(960, 730)
        self.master.configure(background=BG)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", font=("Microsoft YaHei UI", 10), foreground=INK, background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("Card.TLabel", background=CARD)
        style.configure("Muted.TLabel", foreground=MUTED, background=CARD, font=("Microsoft YaHei UI", 9))
        style.configure("Section.TLabel", background=CARD, font=("Microsoft YaHei UI", 11, "bold"))
        style.configure("TEntry", padding=4, fieldbackground=CARD)
        style.configure("TCombobox", padding=4)
        style.configure("TButton", padding=(12, 5), background="#e8eef7", borderwidth=0)
        style.map("TButton", background=[("active", "#dbe6f6")])
        style.configure("Accent.TButton", background=ACCENT, foreground="white", font=("Microsoft YaHei UI", 10, "bold"))
        style.map("Accent.TButton", background=[("disabled", "#b8c6db"), ("active", "#1d4ed8")], foreground=[("disabled", "#f8fafc")])
        style.configure("Card.TCheckbutton", background=CARD)
        style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor="#e3eaf3", borderwidth=0, thickness=8)
        self.grid(sticky="nsew")
        self.master.columnconfigure(0, weight=1)
        self.master.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=3)
        self.columnconfigure(1, weight=2)
        self.rowconfigure(1, weight=1)
        header = tk.Frame(self, bg=INK, padx=20, pady=10)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        tk.Label(header, text="RAW → PNG", bg=INK, fg="white", font=("Microsoft YaHei UI", 22, "bold")).pack(anchor="w")
        tk.Label(header, text="体数据切片工作台   /   选择文件 → 确认参数 → 预览并导出", bg=INK, fg="#c4d4e9", font=("Microsoft YaHei UI", 10)).pack(anchor="w", pady=(4, 0))
        left_host = ttk.Frame(self)
        left_host.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        left_host.columnconfigure(0, weight=1)
        left_host.rowconfigure(0, weight=1)
        self.viewport = tk.Canvas(left_host, bg=BG, highlightthickness=0, width=560)
        self.viewport.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(left_host, orient="vertical", command=self.viewport.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.viewport.configure(yscrollcommand=scroll.set)
        left = ttk.Frame(self.viewport)
        window = self.viewport.create_window(0, 0, anchor="nw", window=left)
        left.bind("<Configure>", lambda _: self.viewport.configure(scrollregion=self.viewport.bbox("all")))
        self.viewport.bind("<Configure>", lambda event: self.viewport.itemconfigure(window, width=event.width))
        def wheel(event):
            if self.viewport.winfo_rootx() <= event.x_root < self.viewport.winfo_rootx() + self.viewport.winfo_width():
                self.viewport.yview_scroll(-int(event.delta / 120), "units")
        self.master.bind("<MouseWheel>", wheel)
        left.columnconfigure(0, weight=1)
        files = self._card(left, 0, "01  文件与输出")
        self._path_row(files, 1, "RAW 文件", self.raw_file, self._choose_raw)
        ttk.Label(files, textvariable=self.file_hint, style="Muted.TLabel", wraplength=490).grid(row=2, column=0, columnspan=3, sticky="w", pady=(2, 4))
        self._path_row(files, 3, "输出目录", self.output_dir, self._choose_output)
        ttk.Label(files, text="留空：在 RAW 旁新建“文件名_png_方向”目录", style="Muted.TLabel").grid(row=4, column=0, columnspan=3, sticky="w", pady=(4, 0))
        geometry = self._card(left, 1, "02  体数据参数")
        dims = ttk.Frame(geometry, style="Card.TFrame")
        dims.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        for col, (label, var) in enumerate((("宽 X", self.width), ("高 Y", self.height), ("深 Z", self.depth))):
            dims.columnconfigure(col, weight=1)
            self._entry(dims, 0, col, label, var)
        row = ttk.Frame(geometry, style="Card.TFrame")
        row.grid(row=2, column=0, columnspan=3, sticky="ew")
        for col, (label, var, values) in enumerate((
            ("数据类型", self.dtype, ("自动", "uint8", "uint16le", "uint16be")),
            ("切片方向", self.axis, ("z · XY 平面", "y · XZ 平面", "x · YZ 平面")),
        )):
            row.columnconfigure(col, weight=1)
            frame = ttk.Frame(row, style="Card.TFrame")
            frame.grid(row=0, column=col, sticky="ew", padx=(0, 8 if col == 0 else 0))
            ttk.Label(frame, text=label, style="Muted.TLabel").pack(anchor="w", pady=(0, 4))
            combo = ttk.Combobox(frame, textvariable=var, values=values, state="readonly", width=16)
            combo.pack(fill="x")
            self.inputs.append(combo)
            combo.bind("<<ComboboxSelected>>", self._invalidate_preview)
        self._button(geometry, "重新识别文件名尺寸", self._read_dims).grid(row=3, column=0, columnspan=3, sticky="w", pady=(9, 0))
        options = self._card(left, 2, "03  导出设置", stretch=True)
        tabs = ttk.Notebook(options)
        tabs.grid(row=1, column=0, columnspan=3, sticky="nsew")
        options.rowconfigure(1, weight=1)
        selection = ttk.Frame(tabs, padding=12, style="Card.TFrame")
        gray = ttk.Frame(tabs, padding=12, style="Card.TFrame")
        tabs.add(selection, text="  切片范围  ")
        tabs.add(gray, text="  灰度与反色  ")
        for col, (label, var) in enumerate((("开始（含）", self.start), ("结束（不含）", self.stop), ("步长", self.step))):
            selection.columnconfigure(col, weight=1)
            self._entry(selection, 0, col, label, var)
        ttk.Label(selection, text="索引从 0 开始；开始、结束留空时导出全部切片。", style="Muted.TLabel").grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 8))
        ttk.Label(selection, text="指定索引（优先于范围）", style="Card.TLabel").grid(row=2, column=0, columnspan=3, sticky="w")
        entry = ttk.Entry(selection, textvariable=self.indexes)
        entry.grid(row=3, column=0, columnspan=3, sticky="ew", pady=4)
        self.inputs.append(entry)
        ttk.Label(selection, text="例如：0, 10, 25；留空则使用上方范围。", style="Muted.TLabel").grid(row=4, column=0, columnspan=3, sticky="w")
        for col, (label, var) in enumerate((("窗口低值", self.window_low), ("窗口高值", self.window_high))):
            gray.columnconfigure(col, weight=1)
            self._entry(gray, 0, col, label, var)
        ttk.Label(gray, text="同时留空：uint8 保留原灰度；uint16 逐张拉伸到 0–255。\n手动窗口可让不同切片使用统一灰度范围。", style="Muted.TLabel").grid(row=1, column=0, columnspan=2, sticky="w", pady=12)
        invert = ttk.Checkbutton(gray, text="反色（亮暗互换）", variable=self.invert, style="Card.TCheckbutton")
        invert.grid(row=2, column=0, columnspan=2, sticky="w")
        self.inputs.append(invert)
        preview = self._card(self, 1, "切片预览", column=1, stretch=True)
        self.canvas = tk.Canvas(preview, bg="#101d30", highlightthickness=0, width=330, height=240)
        self.canvas.grid(row=1, column=0, columnspan=3, sticky="nsew", pady=(0, 10))
        preview.rowconfigure(1, weight=1)
        self.canvas.bind("<Configure>", lambda _: self._draw_preview())
        ttk.Label(preview, textvariable=self.preview_caption, style="Muted.TLabel", wraplength=330).grid(row=2, column=0, columnspan=3, sticky="w", pady=(0, 12))
        controls = ttk.Frame(preview, style="Card.TFrame")
        controls.grid(row=3, column=0, columnspan=3, sticky="ew")
        ttk.Label(controls, text="预览索引", style="Card.TLabel").pack(side="left")
        self.preview_spin = ttk.Spinbox(controls, from_=0, to=0, width=7, textvariable=self.preview_index)
        self.preview_spin.pack(side="left", padx=8)
        self.inputs.append(self.preview_spin)
        self._button(controls, "刷新预览", self._preview).pack(side="right")
        ttk.Separator(preview).grid(row=4, column=0, columnspan=3, sticky="ew", pady=16)
        ttk.Label(preview, text="数据概览", style="Section.TLabel").grid(row=5, column=0, columnspan=3, sticky="w")
        ttk.Label(preview, textvariable=self.summary, style="Muted.TLabel", wraplength=330, justify="left").grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 4))
        ttk.Label(preview, text="输出：8 位灰度 PNG\n预览为缩略图，导出保留切片原始尺寸。", style="Muted.TLabel").grid(row=7, column=0, columnspan=3, sticky="w", pady=(8, 0))
        footer = ttk.Frame(self, padding=12, style="Card.TFrame")
        footer.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, textvariable=self.status, style="Card.TLabel", wraplength=680).grid(row=0, column=0, sticky="w")
        ttk.Label(footer, textvariable=self.counter, style="Muted.TLabel").grid(row=0, column=1, sticky="e", padx=12)
        self.progress = ttk.Progressbar(footer, mode="determinate")
        self.progress.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 8))
        actions = ttk.Frame(footer, style="Card.TFrame")
        actions.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.open_button = ttk.Button(actions, text="打开输出目录", command=self._open_output, state="disabled")
        self.open_button.pack(side="left")
        self.start_button = ttk.Button(actions, text="开始导出 PNG", style="Accent.TButton", command=self._start)
        self.start_button.pack(side="right")
        self.cancel_button = ttk.Button(actions, text="取消转换", command=self._cancel, state="disabled")
        self.cancel_button.pack(side="right", padx=10)
        for var in (self.raw_file, self.width, self.height, self.depth, self.window_low, self.window_high, self.preview_index, self.invert, self.axis, self.dtype):
            var.trace_add("write", self._invalidate_preview)

    def _card(self, parent, row, title, column=0, stretch=False):
        frame = ttk.Frame(parent, padding=12, style="Card.TFrame")
        frame.grid(row=row, column=column, sticky="nsew", pady=(0, 0 if stretch else 12))
        frame.columnconfigure(1, weight=1)
        ttk.Label(frame, text=title, style="Section.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        return frame

    def _button(self, parent, text, command):
        widget = ttk.Button(parent, text=text, command=command)
        self.inputs.append(widget)
        return widget

    def _entry(self, parent, row, column, label, variable):
        frame = ttk.Frame(parent, style="Card.TFrame")
        frame.grid(row=row, column=column, sticky="ew", padx=(0, 8 if column == 0 else 4))
        ttk.Label(frame, text=label, style="Muted.TLabel").pack(anchor="w", pady=(0, 4))
        widget = ttk.Entry(frame, textvariable=variable, width=10)
        widget.pack(fill="x")
        self.inputs.append(widget)

    def _path_row(self, parent, row, label, variable, command):
        ttk.Label(parent, text=label, style="Card.TLabel").grid(row=row, column=0, sticky="w", padx=(0, 10))
        widget = ttk.Entry(parent, textvariable=variable)
        widget.grid(row=row, column=1, sticky="ew")
        self.inputs.append(widget)
        self._button(parent, "浏览…", command).grid(row=row, column=2, padx=(8, 0))

    def _invalidate_preview(self, *_):
        self.preview_image = self.photo = None
        self.summary.set("参数已更改，请刷新预览以核对数据。")
        self.preview_caption.set("刷新预览以应用当前参数")
        self._draw_preview()

    def _choose_raw(self):
        filename = filedialog.askopenfilename(title="选择 RAW 文件", filetypes=[("RAW 文件", "*.raw"), ("所有文件", "*.*")])
        if filename:
            self.raw_file.set(filename)
            self.preview_index.set("0")
            self.file_hint.set(f"{Path(filename).stat().st_size / 1024**2:,.2f} MiB · {Path(filename).name}")
            for var in (self.width, self.height, self.depth):
                var.set("")
            self._read_dims(quiet=True)

    def _choose_output(self):
        directory = filedialog.askdirectory(title="选择 PNG 输出目录")
        if directory:
            self.output_dir.set(directory)

    def _read_dims(self, quiet=False):
        try:
            width, height, depth = parse_dims_from_name(Path(self.raw_file.get()))
            for var, number in zip((self.width, self.height, self.depth), (width, height, depth)):
                var.set(str(number))
            self.status.set("已识别尺寸 · 请核对数据类型并刷新预览")
        except ValueError as exc:
            self.status.set(str(exc))
            if not quiet:
                messagebox.showwarning("手动填写尺寸", str(exc), parent=self.master)

    @staticmethod
    def _optional_int(text, name):
        try:
            return int(text) if text.strip() else None
        except ValueError as exc:
            raise ValueError(f"{name}必须是整数。") from exc

    def _parameters(self):
        if not self.raw_file.get().strip():
            raise ValueError("请先选择 RAW 文件。")
        try:
            dims = tuple(int(v.get()) for v in (self.width, self.height, self.depth))
            step = int(self.step.get())
        except ValueError as exc:
            raise ValueError("宽、高、深度和步长必须是整数。") from exc
        low_text, high_text = self.window_low.get().strip(), self.window_high.get().strip()
        if bool(low_text) != bool(high_text):
            raise ValueError("窗口低值和高值需要同时填写或同时留空。")
        window = None
        if low_text:
            try:
                window = float(low_text), float(high_text)
            except ValueError as exc:
                raise ValueError("灰度窗口必须是数字。") from exc
            if not all(math.isfinite(v) for v in window) or window[1] <= window[0]:
                raise ValueError("灰度窗口须为有限数字，且高值必须大于低值。")
        return (
            Path(self.raw_file.get().strip()), Path(self.output_dir.get().strip()) if self.output_dir.get().strip() else None,
            dims, None if self.dtype.get() == "自动" else self.dtype.get(), self.axis.get()[0], self.indexes.get(),
            self._optional_int(self.start.get(), "开始索引"), self._optional_int(self.stop.get(), "结束索引"),
            step, window, self.invert.get(),
        )

    def _preview(self):
        try:
            p = self._parameters()
            dims, dtype = inspect_volume(p[0], p[2], p[3])
            axis_size = dict(zip("xyz", dims))[p[4]]
            index = int(self.preview_index.get())
            if not 0 <= index < axis_size:
                raise ValueError(f"预览索引须在 0 至 {axis_size - 1} 之间。")
            self.preview_spin.configure(to=axis_size - 1)
            volume = np.memmap(p[0], dtype=dtype, mode="r", shape=tuple(reversed(dims)))
            try:
                image = scale_to_uint8(get_plane(volume, p[4], index), p[9], p[10])
                self.preview_image = Image.fromarray(image).copy()
            finally:
                del volume
            self.preview_caption.set(f"{p[4].upper()} = {index}  ·  {image.shape[1]} × {image.shape[0]} 像素")
            self.summary.set(f"体尺寸：{dims[0]} × {dims[1]} × {dims[2]}\n类型：{dtype.name}（{self.dtype.get()}）\n当前方向：共 {axis_size:,} 张切片\n有效索引：0 – {axis_size - 1}")
            self._draw_preview()
            self.status.set("预览已更新 · 确认参数后即可导出")
        except (ValueError, OSError) as exc:
            messagebox.showerror("无法预览", str(exc), parent=self.master)

    def _draw_preview(self):
        self.canvas.delete("all")
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if self.preview_image is None:
            self.canvas.create_text(width / 2, height / 2, text="切片预览\n\n选择文件并点击「刷新预览」", fill="#a8bbd5", font=("Microsoft YaHei UI", 11), justify="center")
        else:
            image = self.preview_image.copy()
            image.thumbnail((max(1, width - 24), max(1, height - 24)), Image.Resampling.LANCZOS)
            self.photo = ImageTk.PhotoImage(image)
            self.canvas.create_image(width / 2, height / 2, image=self.photo)

    def _set_running(self, running):
        self.running = running
        for widget in self.inputs:
            widget.state(["disabled" if running else "!disabled"])
        self.start_button.configure(state="disabled" if running else "normal")
        self.cancel_button.configure(state="normal" if running else "disabled")

    def _start(self):
        if self.running:
            return
        try:
            p = self._parameters()
            dims, _ = inspect_volume(p[0], p[2], p[3])
            indexes = choose_indexes(dict(zip("xyz", dims))[p[4]], parse_index_list(p[5]), *p[6:9])
            if not len(indexes):
                raise ValueError("没有可导出的切片，请检查索引范围。")
            output = p[1] or p[0].with_name(f"{p[0].stem}_png_{p[4]}")
            existing = sum((output / f"{p[4]}_{i:04d}.png").exists() for i in indexes) if output.exists() else 0
            if existing and not messagebox.askyesno("确认覆盖 PNG", f"输出目录中已有 {existing} 张同名切片。\n继续将覆盖这些 PNG，是否继续？\n\n{output}", parent=self.master):
                return
        except (ValueError, OSError) as exc:
            messagebox.showerror("请检查参数", str(exc), parent=self.master)
            return
        self.cancel_event.clear()
        self.started_at = time.monotonic()
        self._set_running(True)
        self.open_button.configure(state="disabled")
        self.last_output = output
        self.progress.configure(value=0, maximum=len(indexes))
        self.counter.set(f"0 / {len(indexes):,}")
        self.status.set("正在导出 · 可随时取消，已完成的 PNG 会保留")
        threading.Thread(target=self._worker, args=(p,), daemon=True).start()

    def _worker(self, parameters):
        last_update = 0.0
        def progress(done, total, path):
            nonlocal last_update
            now = time.monotonic()
            if now - last_update >= 0.08 or done == total:
                self.events.put(("progress", (done, total, path)))
                last_update = now
        try:
            self.events.put(("done", convert(*parameters, progress=progress, should_cancel=self.cancel_event.is_set)))
        except ConversionCancelled as exc:
            self.events.put(("cancelled", (exc.output, exc.count)))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def _cancel(self):
        self.cancel_event.set()
        self.cancel_button.configure(state="disabled")
        self.status.set("正在取消 · 等待当前切片写入完成")

    def _poll_events(self):
        try:
            while True:
                event, payload = self.events.get_nowait()
                if event == "progress":
                    done, total, path = payload
                    self.progress.configure(maximum=total, value=done)
                    self.counter.set(f"{done:,} / {total:,}  ·  {done / total:.0%}")
                    self.status.set(f"正在导出 {path.name} · 已用 {time.monotonic() - self.started_at:.1f} 秒")
                else:
                    self._set_running(False)
                    if event in ("done", "cancelled"):
                        output, total = payload
                        self.last_output = output
                        self.open_button.configure(state="normal" if output.is_dir() else "disabled")
                        self.progress.configure(value=total)
                        self.counter.set(f"{total:,} 张 · {'完成' if event == 'done' else '已取消'}")
                        self.status.set(f"{'导出完成' if event == 'done' else '已取消，保留已完成切片'} · {output}")
                    else:
                        self.status.set(f"转换失败 · {payload}")
                        if self.last_output and self.last_output.is_dir():
                            self.open_button.configure(state="normal")
                        messagebox.showerror("转换失败", str(payload), parent=self.master)
                    if self.close_pending:
                        self.master.destroy()
                        return
        except queue.Empty:
            pass
        self.poll_id = self.after(80, self._poll_events)

    def _open_output(self):
        if self.last_output:
            try:
                os.startfile(self.last_output)
            except OSError as exc:
                messagebox.showerror("无法打开目录", str(exc), parent=self.master)

    def _close(self):
        if self.running:
            if messagebox.askyesno("退出工具", "正在导出，是否取消并退出？\n已完成的 PNG 会保留。", parent=self.master):
                self.close_pending = True
                self._cancel()
        else:
            self.master.destroy()


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        from self_test import run
        run(Path(sys.argv[2]))
        return
    root = tk.Tk()
    ConverterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
