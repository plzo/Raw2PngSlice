"""RAW 体数据转 PNG 切片的转换逻辑及命令行入口。"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
from PIL import Image

DTYPES = {
    "uint8": np.dtype("uint8"),
    "uint16le": np.dtype("<u2"),
    "uint16be": np.dtype(">u2"),
}
ProgressCallback = Callable[[int, int, Path], None]


class ConversionCancelled(Exception):
    """User cancellation; completed PNG files are retained."""

    def __init__(self, output: Path, count: int) -> None:
        self.output = output
        self.count = count
        super().__init__(f"已取消，保留已导出的 {count} 张 PNG：{output}")


def parse_dims_from_name(path: Path) -> tuple[int, int, int]:
    """Return width, height, depth parsed from ``[WxHxD...]`` in a name."""
    match = re.search(r"\[(\d+)x(\d+)x(\d+)(?:-[^\]]+)?\]", path.name)
    if not match:
        raise ValueError("无法从文件名识别尺寸，请手动填写宽、高、深度。")
    return tuple(int(part) for part in match.groups())


def infer_dtype(path: Path, voxel_count: int) -> str:
    size = path.stat().st_size
    if size == voxel_count:
        return "uint8"
    if size == voxel_count * 2:
        return "uint16le"
    raise ValueError(
        f"文件大小为 {size:,} 字节，与当前尺寸下的 uint8（{voxel_count:,} 字节）"
        f"或 uint16（{voxel_count * 2:,} 字节）不匹配。"
    )


def parse_index_list(value: str | None) -> list[int] | None:
    if not value or not value.strip():
        return None
    try:
        indexes = [int(part.strip()) for part in value.replace("，", ",").split(",") if part.strip()]
        if not indexes:
            raise ValueError
        return list(dict.fromkeys(indexes))
    except ValueError as exc:
        raise ValueError("指定索引应为以英文逗号分隔的整数。") from exc


def choose_indexes(
    axis_size: int,
    explicit_indexes: list[int] | None,
    start: int | None,
    stop: int | None,
    step: int,
) -> range | list[int]:
    if step <= 0:
        raise ValueError("步长必须为正整数。")
    if explicit_indexes is not None:
        bad = [index for index in explicit_indexes if index < 0 or index >= axis_size]
        if bad:
            raise ValueError(f"切片索引超出范围 0 至 {axis_size - 1}：{bad}")
        return explicit_indexes
    start = 0 if start is None else start
    stop = axis_size if stop is None else stop
    if not 0 <= start <= axis_size or not 0 <= stop <= axis_size:
        raise ValueError(f"开始和结束索引必须在 0 至 {axis_size} 之间。")
    if start > stop:
        raise ValueError("开始索引不能大于结束索引。")
    return range(start, stop, step)


def get_plane(volume: np.memmap, axis: str, index: int) -> np.ndarray:
    if axis == "z":
        return volume[index, :, :]
    if axis == "y":
        return volume[:, index, :]
    if axis == "x":
        return volume[:, :, index].T
    raise ValueError(f"不支持的切片方向：{axis}")


def scale_to_uint8(
    plane: np.ndarray, window: tuple[float, float] | None, invert: bool
) -> np.ndarray:
    if window is None and plane.dtype == np.uint8:
        out = np.asarray(plane)
    else:
        plane_float = plane.astype(np.float32, copy=False)
        low, high = window if window is not None else (
            float(np.min(plane_float)), float(np.max(plane_float))
        )
        if window is None and high == low:
            out = np.zeros(plane.shape, dtype=np.uint8)
        else:
            if not math.isfinite(low) or not math.isfinite(high) or high <= low:
                raise ValueError("灰度窗口须为有限数字，且高值必须大于低值。")
            out = np.clip((plane_float - low) * 255.0 / (high - low), 0, 255).astype(np.uint8)
    if invert:
        out = 255 - out
    return np.ascontiguousarray(out)


def inspect_volume(
    raw_file: Path, dims: tuple[int, int, int] | None, dtype_name: str | None,
) -> tuple[tuple[int, int, int], np.dtype]:
    """Validate file size and return dimensions and resolved dtype without reading data."""
    raw_file = Path(raw_file)
    if not raw_file.is_file():
        raise ValueError(f"找不到 RAW 文件：{raw_file}")
    dims = parse_dims_from_name(raw_file) if dims is None else dims
    if len(dims) != 3 or min(dims) <= 0:
        raise ValueError("宽、高、深度必须为正整数。")
    voxel_count = math.prod(dims)
    dtype_name = infer_dtype(raw_file, voxel_count) if dtype_name is None else dtype_name
    if dtype_name not in DTYPES:
        raise ValueError(f"不支持的数据类型：{dtype_name}")
    dtype = DTYPES[dtype_name]
    expected_size = voxel_count * dtype.itemsize
    if raw_file.stat().st_size != expected_size:
        raise ValueError(
            f"文件大小不匹配：当前 RAW 为 {raw_file.stat().st_size:,} 字节，"
            f"但 {dims[0]}×{dims[1]}×{dims[2]} 的 {dtype_name} 应为 {expected_size:,} 字节。"
        )
    return dims, dtype


def convert(
    raw_file: Path,
    output_dir: Path | None,
    dims: tuple[int, int, int] | None,
    dtype_name: str | None,
    axis: str,
    index_text: str | None,
    start: int | None,
    stop: int | None,
    step: int,
    window: tuple[float, float] | None,
    invert: bool,
    progress: ProgressCallback | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> tuple[Path, int]:
    """Convert selected slices and return the output directory and slice count."""
    raw_file = Path(raw_file)
    dims, dtype = inspect_volume(raw_file, dims, dtype_name)
    width, height, depth = dims
    if window is not None and (not all(math.isfinite(v) for v in window) or window[1] <= window[0]):
        raise ValueError("灰度窗口须为有限数字，且高值必须大于低值。")
    axis_sizes = {"z": depth, "y": height, "x": width}
    if axis not in axis_sizes:
        raise ValueError(f"不支持的切片方向：{axis}")
    indexes = choose_indexes(axis_sizes[axis], parse_index_list(index_text), start, stop, step)
    total = len(indexes)
    if total == 0:
        raise ValueError("没有可导出的切片，请检查索引范围。")
    output_dir = output_dir or raw_file.with_name(f"{raw_file.stem}_png_{axis}")
    output_dir.mkdir(parents=True, exist_ok=True)
    volume = np.memmap(raw_file, dtype=dtype, mode="r", shape=(depth, height, width))
    try:
        for count, index in enumerate(indexes, start=1):
            if should_cancel and should_cancel():
                raise ConversionCancelled(output_dir, count - 1)
            png = scale_to_uint8(get_plane(volume, axis, index), window, invert)
            out_path = output_dir / f"{axis}_{index:04d}.png"
            Image.fromarray(png).save(out_path)
            if progress:
                progress(count, total, out_path)
    finally:
        del volume
    return output_dir, total


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="将无文件头 RAW 体数据转换为 PNG 切片。")
    parser.add_argument("raw_file", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--dims", nargs=3, type=int, metavar=("宽", "高", "深度"))
    parser.add_argument("--dtype", choices=["auto", *DTYPES], default="auto")
    parser.add_argument("--axis", choices=("z", "y", "x"), default="z")
    parser.add_argument("--index", default="", help="逗号分隔的切片索引。")
    parser.add_argument("--start", type=int)
    parser.add_argument("--stop", type=int)
    parser.add_argument("--step", type=int, default=1)
    parser.add_argument("--window", nargs=2, type=float, metavar=("低值", "高值"))
    parser.add_argument("--invert", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        output, total = convert(
            args.raw_file, args.output, tuple(args.dims) if args.dims else None,
            None if args.dtype == "auto" else args.dtype, args.axis, args.index,
            args.start, args.stop, args.step, tuple(args.window) if args.window else None,
            args.invert,
            lambda count, all_count, path: print(f"[{count}/{all_count}] {path}"),
        )
    except (ValueError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    print(f"完成：已导出 {total} 张 PNG 至 {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
