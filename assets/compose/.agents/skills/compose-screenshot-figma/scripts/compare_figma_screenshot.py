#!/usr/bin/env python3
"""Compare a rendered Jetpack Compose preview PNG against a Figma reference PNG.

Produces deterministic metrics (MAE, RMSE, pixel-diff %, tile SSIM, aspect-ratio delta,
spatial hotspots), a dynamic intensity diff heatmap (`diff-heatmap.png`), and a 3-panel
composite (`side-by-side.png`: Figma | Compose | Diff Heatmap) for visual inspection.

Uses Pillow (`PIL`) when available and falls back cleanly to a pure-Python stdlib PNG
codec + bilinear resampler so it works on any Python 3 installation with zero deps.

Usage:
  compare_figma_screenshot.py --figma <ref.png> --compose <rendered.png> --out <dir> [--json]
  compare_figma_screenshot.py --self-test
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import struct
import sys
import tempfile
import zlib
from pathlib import Path

try:
    from PIL import Image as _PILImage  # type: ignore
except Exception:
    _PILImage = None

PNG_SIG = b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------------------
# Pure-stdlib PNG codec & bilinear resizer (fallback when Pillow is absent)
# ---------------------------------------------------------------------------

def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _read_png_stdlib(path: Path) -> tuple[int, int, bytearray]:
    """Decode an 8-bit PNG into (width, height, flat RGB bytearray composited on white)."""
    data = path.read_bytes()
    if data[:8] != PNG_SIG:
        raise ValueError(f"{path} is not a valid PNG file")

    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    palette: list[tuple[int, int, int]] = []
    trns = b""
    idat = bytearray()

    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
        elif ctype == b"PLTE":
            palette = [(chunk[i], chunk[i + 1], chunk[i + 2]) for i in range(0, len(chunk), 3)]
        elif ctype == b"tRNS":
            trns = chunk
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break

    if interlace != 0:
        raise ValueError(f"interlaced PNG requires Pillow: {path}")
    if bit_depth != 8:
        raise ValueError(f"bit depth {bit_depth} PNG requires Pillow: {path}")

    bpp_map = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    if color_type not in bpp_map:
        raise ValueError(f"unsupported PNG color type {color_type}: {path}")
    bpp = bpp_map[color_type]
    stride = width * bpp

    raw = zlib.decompress(bytes(idat))
    expected = height * (stride + 1)
    if len(raw) < expected:
        raise ValueError(f"truncated PNG image data: {path}")

    recon = bytearray(height * stride)
    prev = bytearray(stride)
    idx = 0
    for y in range(height):
        ftype = raw[idx]
        idx += 1
        row = bytearray(raw[idx:idx + stride])
        idx += stride
        if ftype == 1:  # Sub
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ftype == 2:  # Up
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                up = prev[i]
                up_left = prev[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + _paeth(left, up, up_left)) & 0xFF
        elif ftype != 0:
            raise ValueError(f"unknown PNG filter type {ftype}: {path}")
        recon[y * stride:(y + 1) * stride] = row
        prev = row

    rgb = bytearray(width * height * 3)
    if color_type == 2:  # RGB
        rgb[:] = recon
    elif color_type == 6:  # RGBA -> composite on white
        j = 0
        for i in range(0, len(recon), 4):
            a = recon[i + 3]
            if a == 255:
                rgb[j] = recon[i]
                rgb[j + 1] = recon[i + 1]
                rgb[j + 2] = recon[i + 2]
            elif a == 0:
                rgb[j] = rgb[j + 1] = rgb[j + 2] = 255
            else:
                inv = 255 - a
                rgb[j] = (recon[i] * a + 255 * inv) // 255
                rgb[j + 1] = (recon[i + 1] * a + 255 * inv) // 255
                rgb[j + 2] = (recon[i + 2] * a + 255 * inv) // 255
            j += 3
    elif color_type == 0:  # Grayscale
        j = 0
        for v in recon:
            rgb[j] = rgb[j + 1] = rgb[j + 2] = v
            j += 3
    elif color_type == 4:  # Grayscale + Alpha
        j = 0
        for i in range(0, len(recon), 2):
            v, a = recon[i], recon[i + 1]
            c = (v * a + 255 * (255 - a)) // 255
            rgb[j] = rgb[j + 1] = rgb[j + 2] = c
            j += 3
    elif color_type == 3:  # Indexed palette
        j = 0
        for p_idx in recon:
            r, g, b = palette[p_idx] if p_idx < len(palette) else (0, 0, 0)
            a = trns[p_idx] if p_idx < len(trns) else 255
            if a < 255:
                inv = 255 - a
                r = (r * a + 255 * inv) // 255
                g = (g * a + 255 * inv) // 255
                b = (b * a + 255 * inv) // 255
            rgb[j] = r
            rgb[j + 1] = g
            rgb[j + 2] = b
            j += 3
    return width, height, rgb


def _write_png_stdlib(path: Path, width: int, height: int, rgb: bytes | bytearray) -> None:
    """Write an 8-bit RGB PNG using stdlib zlib."""
    def chunk(ctype: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    stride = width * 3
    raw = bytearray(height * (stride + 1))
    for y in range(height):
        raw[y * (stride + 1)] = 0
        raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)] = rgb[y * stride:(y + 1) * stride]
    compressed = zlib.compress(bytes(raw), level=6)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(PNG_SIG + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b""))


def _resize_rgb_stdlib(
    rgb: bytearray, src_w: int, src_h: int, dst_w: int, dst_h: int
) -> bytearray:
    """Bilinear resize of a flat RGB bytearray."""
    if src_w == dst_w and src_h == dst_h:
        return bytearray(rgb)
    out = bytearray(dst_w * dst_h * 3)
    x_ratio = (src_w - 1) / max(dst_w - 1, 1)
    y_ratio = (src_h - 1) / max(dst_h - 1, 1)
    src_stride = src_w * 3

    x_coords = []
    for x in range(dst_w):
        fx = x * x_ratio
        x0 = int(fx)
        x1 = min(x0 + 1, src_w - 1)
        wx = fx - x0
        x_coords.append((x0 * 3, x1 * 3, wx, 1.0 - wx))

    out_i = 0
    for y in range(dst_h):
        fy = y * y_ratio
        y0 = int(fy)
        y1 = min(y0 + 1, src_h - 1)
        wy = fy - y0
        wy0 = 1.0 - wy
        r0 = y0 * src_stride
        r1 = y1 * src_stride
        for x0_3, x1_3, wx, wx0 in x_coords:
            p00 = r0 + x0_3
            p10 = r0 + x1_3
            p01 = r1 + x0_3
            p11 = r1 + x1_3
            w00 = wx0 * wy0
            w10 = wx * wy0
            w01 = wx0 * wy
            w11 = wx * wy
            out[out_i] = int(
                rgb[p00] * w00 + rgb[p10] * w10 + rgb[p01] * w01 + rgb[p11] * w11 + 0.5
            )
            out[out_i + 1] = int(
                rgb[p00 + 1] * w00 + rgb[p10 + 1] * w10 + rgb[p01 + 1] * w01 + rgb[p11 + 1] * w11 + 0.5
            )
            out[out_i + 2] = int(
                rgb[p00 + 2] * w00 + rgb[p10 + 2] * w10 + rgb[p01 + 2] * w01 + rgb[p11 + 2] * w11 + 0.5
            )
            out_i += 3
    return out


# ---------------------------------------------------------------------------
# Unified image I/O (Pillow fast path + stdlib fallback)
# ---------------------------------------------------------------------------

def load_rgb(path: Path, force_stdlib: bool = False) -> tuple[int, int, bytearray]:
    if _PILImage is not None and not force_stdlib:
        with _PILImage.open(path) as im:
            if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                rgba = im.convert("RGBA")
                bg = _PILImage.new("RGBA", rgba.size, (255, 255, 255, 255))
                im = _PILImage.alpha_composite(bg, rgba).convert("RGB")
            else:
                im = im.convert("RGB")
            w, h = im.size
            return w, h, bytearray(im.tobytes())
    return _read_png_stdlib(path)


def save_rgb(path: Path, width: int, height: int, rgb: bytes | bytearray, force_stdlib: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if _PILImage is not None and not force_stdlib:
        im = _PILImage.frombytes("RGB", (width, height), bytes(rgb))
        im.save(path, format="PNG")
        return
    _write_png_stdlib(path, width, height, rgb)


def resize_rgb(
    rgb: bytearray, src_w: int, src_h: int, dst_w: int, dst_h: int, force_stdlib: bool = False
) -> bytearray:
    if src_w == dst_w and src_h == dst_h:
        return bytearray(rgb)
    if _PILImage is not None and not force_stdlib:
        im = _PILImage.frombytes("RGB", (src_w, src_h), bytes(rgb))
        resample = getattr(_PILImage, "Resampling", _PILImage).BILINEAR
        im = im.resize((dst_w, dst_h), resample=resample)
        return bytearray(im.tobytes())
    return _resize_rgb_stdlib(rgb, src_w, src_h, dst_w, dst_h)


def crop_top(rgb: bytearray, width: int, height: int, pixels: int) -> tuple[int, int, bytearray]:
    if pixels <= 0:
        return width, height, rgb
    if pixels >= height:
        raise ValueError(f"crop_top ({pixels}px) must be less than image height ({height}px)")
    start = pixels * width * 3
    return width, height - pixels, bytearray(rgb[start:])


# ---------------------------------------------------------------------------
# Comparison, metrics, heatmap & 3-panel side-by-side composite
# ---------------------------------------------------------------------------

def compute_tile_ssim(
    a: bytearray, b: bytearray, width: int, height: int, tile: int = 16
) -> float:
    """Mean luminance SSIM over non-overlapping tiles (fast, deterministic)."""
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2
    stride = width * 3
    scores: list[float] = []

    for ty in range(0, height, tile):
        y_end = min(ty + tile, height)
        for tx in range(0, width, tile):
            x_end = min(tx + tile, width)
            n = 0
            sum_x = sum_y = sum_xx = sum_yy = sum_xy = 0.0
            for y in range(ty, y_end):
                row_off = y * stride
                for x in range(tx, x_end):
                    i = row_off + x * 3
                    lx = 0.299 * a[i] + 0.587 * a[i + 1] + 0.114 * a[i + 2]
                    ly = 0.299 * b[i] + 0.587 * b[i + 1] + 0.114 * b[i + 2]
                    sum_x += lx
                    sum_y += ly
                    sum_xx += lx * lx
                    sum_yy += ly * ly
                    sum_xy += lx * ly
                    n += 1
            if n == 0:
                continue
            mu_x = sum_x / n
            mu_y = sum_y / n
            var_x = max(0.0, sum_xx / n - mu_x * mu_x)
            var_y = max(0.0, sum_yy / n - mu_y * mu_y)
            cov_xy = sum_xy / n - mu_x * mu_y
            num = (2.0 * mu_x * mu_y + c1) * (2.0 * cov_xy + c2)
            den = (mu_x * mu_x + mu_y * mu_y + c1) * (var_x + var_y + c2)
            scores.append(num / den if den > 0 else 1.0)

    return sum(scores) / len(scores) if scores else 1.0


def build_side_by_side(
    figma: bytearray, compose: bytearray, heatmap: bytearray, width: int, height: int
) -> tuple[int, int, bytearray]:
    """Build a 3-panel horizontal composite [Figma | Compose | Heatmap] with 4px dividers."""
    div = 4
    total_w = width * 3 + div * 2
    out = bytearray(total_w * height * 3)
    div_color = bytes((64, 68, 76)) * div
    row_bytes = width * 3
    out_stride = total_w * 3

    for y in range(height):
        src_start = y * row_bytes
        src_end = src_start + row_bytes
        dst = y * out_stride
        out[dst:dst + row_bytes] = figma[src_start:src_end]
        dst += row_bytes
        out[dst:dst + div * 3] = div_color
        dst += div * 3
        out[dst:dst + row_bytes] = compose[src_start:src_end]
        dst += row_bytes
        out[dst:dst + div * 3] = div_color
        dst += div * 3
        out[dst:dst + row_bytes] = heatmap[src_start:src_end]

    return total_w, height, out


def compare_images(
    figma_path: Path,
    compose_path: Path,
    out_dir: Path,
    *,
    crop_top_figma: int = 0,
    crop_top_compose: int = 0,
    channel_tolerance: int = 12,
    major_tolerance: int = 40,
    match_pixel_pct: float = 3.0,
    minor_pixel_pct: float = 10.0,
    match_ssim: float = 0.92,
    minor_ssim: float = 0.80,
    max_width: int = 720,
    force_stdlib: bool = False,
) -> dict:
    fw, fh, f_rgb = load_rgb(figma_path, force_stdlib=force_stdlib)
    cw, ch, c_rgb = load_rgb(compose_path, force_stdlib=force_stdlib)

    orig_figma = {"width": fw, "height": fh}
    orig_compose = {"width": cw, "height": ch}

    if crop_top_figma > 0:
        fw, fh, f_rgb = crop_top(f_rgb, fw, fh, crop_top_figma)
    if crop_top_compose > 0:
        cw, ch, c_rgb = crop_top(c_rgb, cw, ch, crop_top_compose)

    ar_f = fw / max(fh, 1)
    ar_c = cw / max(ch, 1)
    ar_delta = abs(ar_f - ar_c) / max(ar_f, ar_c, 1e-6)

    # Normalize to the smaller image dimensions (capped by max_width for crisp fast diffs).
    target_w = min(fw, cw, max_width)
    scale = target_w / max(min(fw, cw), 1)
    target_h = max(1, int(round(min(fh, ch) * scale)))

    f_norm = resize_rgb(f_rgb, fw, fh, target_w, target_h, force_stdlib=force_stdlib)
    c_norm = resize_rgb(c_rgb, cw, ch, target_w, target_h, force_stdlib=force_stdlib)

    total_pixels = target_w * target_h
    heatmap = bytearray(total_pixels * 3)

    # 4 vertical bands x 3 horizontal columns = 12 spatial cells for hotspot reporting.
    grid_rows, grid_cols = 4, 3
    row_names = ("top", "upper-mid", "lower-mid", "bottom")
    col_names = ("left", "center", "right")
    cell_total = [0] * (grid_rows * grid_cols)
    cell_diff = [0] * (grid_rows * grid_cols)
    cell_major = [0] * (grid_rows * grid_cols)

    abs_sum = 0
    sq_sum = 0
    diff_pixels = 0
    major_pixels = 0

    for y in range(target_h):
        gr = min(grid_rows - 1, (y * grid_rows) // target_h)
        row_off = y * target_w * 3
        for x in range(target_w):
            gc = min(grid_cols - 1, (x * grid_cols) // target_w)
            cell = gr * grid_cols + gc
            cell_total[cell] += 1

            i = row_off + x * 3
            dr = abs(f_norm[i] - c_norm[i])
            dg = abs(f_norm[i + 1] - c_norm[i + 1])
            db = abs(f_norm[i + 2] - c_norm[i + 2])

            abs_sum += dr + dg + db
            sq_sum += dr * dr + dg * dg + db * db
            m = dr if dr >= dg else dg
            if db > m:
                m = db

            # Desaturated Compose base so visual structure stays readable under highlights.
            luma = (c_norm[i] * 77 + c_norm[i + 1] * 150 + c_norm[i + 2] * 29) >> 8
            base = (luma * 2 + 255) // 3

            if m > major_tolerance:
                diff_pixels += 1
                major_pixels += 1
                cell_diff[cell] += 1
                cell_major[cell] += 1
                intensity = min(1.0, (m - major_tolerance) / max(255 - major_tolerance, 1))
                # High-contrast magenta/red for genuine layout or color defects.
                heatmap[i] = 255
                heatmap[i + 1] = int(40 * (1.0 - intensity))
                heatmap[i + 2] = int(90 + 130 * intensity)
            elif m > channel_tolerance:
                diff_pixels += 1
                cell_diff[cell] += 1
                # Muted amber for subtle anti-aliasing / font-hinting differences.
                heatmap[i] = min(255, int(base * 0.45 + 245 * 0.55))
                heatmap[i + 1] = min(255, int(base * 0.45 + 175 * 0.55))
                heatmap[i + 2] = int(base * 0.45)
            else:
                heatmap[i] = heatmap[i + 1] = heatmap[i + 2] = base

    mae = abs_sum / max(total_pixels * 3, 1)
    rmse = math.sqrt(sq_sum / max(total_pixels * 3, 1))
    diff_pct = (diff_pixels * 100.0) / max(total_pixels, 1)
    major_pct = (major_pixels * 100.0) / max(total_pixels, 1)
    ssim = compute_tile_ssim(f_norm, c_norm, target_w, target_h)

    hotspots = []
    for gr in range(grid_rows):
        for gc in range(grid_cols):
            cell = gr * grid_cols + gc
            if cell_total[cell] == 0:
                continue
            d_pct = (cell_diff[cell] * 100.0) / cell_total[cell]
            m_pct = (cell_major[cell] * 100.0) / cell_total[cell]
            if d_pct >= 1.0:
                hotspots.append({
                    "region": f"{row_names[gr]}-{col_names[gc]}",
                    "diff_pixel_pct": round(d_pct, 2),
                    "major_diff_pixel_pct": round(m_pct, 2),
                    "bounds_norm": {
                        "x0": round(gc / grid_cols, 3),
                        "y0": round(gr / grid_rows, 3),
                        "x1": round((gc + 1) / grid_cols, 3),
                        "y1": round((gr + 1) / grid_rows, 3),
                    },
                })
    hotspots.sort(key=lambda h: (h["major_diff_pixel_pct"], h["diff_pixel_pct"]), reverse=True)
    hotspots = hotspots[:4]

    if diff_pct <= match_pixel_pct and ssim >= match_ssim and ar_delta <= 0.05:
        verdict = "MATCH"
    elif diff_pct <= minor_pixel_pct and ssim >= minor_ssim and ar_delta <= 0.08:
        verdict = "MINOR_DELTA"
    else:
        verdict = "MISMATCH"

    out_dir.mkdir(parents=True, exist_ok=True)
    heatmap_path = out_dir / "diff-heatmap.png"
    side_by_side_path = out_dir / "side-by-side.png"
    metrics_path = out_dir / "metrics.json"

    save_rgb(heatmap_path, target_w, target_h, heatmap, force_stdlib=force_stdlib)
    sbs_w, sbs_h, sbs_rgb = build_side_by_side(f_norm, c_norm, heatmap, target_w, target_h)
    save_rgb(side_by_side_path, sbs_w, sbs_h, sbs_rgb, force_stdlib=force_stdlib)

    result = {
        "verdict": verdict,
        "figma": str(figma_path),
        "compose": str(compose_path),
        "backend": "stdlib" if (force_stdlib or _PILImage is None) else "pillow",
        "dimensions": {
            "figma": orig_figma,
            "compose": orig_compose,
            "compared": {"width": target_w, "height": target_h},
            "aspect_ratio_delta": round(ar_delta, 4),
            "aspect_ratio_warning": ar_delta > 0.05,
        },
        "metrics": {
            "ssim": round(ssim, 4),
            "mae": round(mae, 2),
            "rmse": round(rmse, 2),
            "diff_pixel_pct": round(diff_pct, 2),
            "major_diff_pixel_pct": round(major_pct, 2),
            "channel_tolerance": channel_tolerance,
            "major_tolerance": major_tolerance,
        },
        "hotspots": hotspots,
        "artifacts": {
            "heatmap": str(heatmap_path),
            "side_by_side": str(side_by_side_path),
            "metrics": str(metrics_path),
        },
    }
    metrics_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def resolve_single_path(pattern: str, label: str) -> Path:
    p = Path(pattern)
    if p.is_file():
        return p
    matches = sorted(glob.glob(pattern))
    if len(matches) == 1:
        return Path(matches[0])
    if len(matches) > 1:
        raise FileNotFoundError(
            f"{label} glob {pattern!r} matched {len(matches)} files: {', '.join(matches[:5])}"
        )
    raise FileNotFoundError(f"{label} file not found: {pattern}")


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

def self_test() -> int:
    failures: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        if ok:
            print(f"  ok   {name}")
        else:
            failures.append(f"{name}: {detail}")
            print(f"  FAIL {name} {detail}")

    def make_solid_with_bar(w: int, h: int, bg: tuple[int, int, int], bar: tuple[int, int, int] | None) -> bytearray:
        buf = bytearray(w * h * 3)
        for y in range(h):
            color = bar if (bar is not None and y >= (h * 3) // 4) else bg
            for x in range(w):
                i = (y * w + x) * 3
                buf[i], buf[i + 1], buf[i + 2] = color
        return buf

    with tempfile.TemporaryDirectory(prefix="compare-figma-selftest-") as td:
        root = Path(td)
        for force_stdlib in (True, False) if _PILImage is not None else (True,):
            mode = "stdlib" if force_stdlib else "pillow"
            # 1. Identical images (2x Figma vs 1x Compose) -> MATCH
            f1 = root / f"figma_2x_{mode}.png"
            c1 = root / f"compose_1x_{mode}.png"
            save_rgb(f1, 120, 240, make_solid_with_bar(120, 240, (240, 242, 245), (30, 80, 220)), force_stdlib=force_stdlib)
            save_rgb(c1, 60, 120, make_solid_with_bar(60, 120, (240, 242, 245), (30, 80, 220)), force_stdlib=force_stdlib)
            res = compare_images(f1, c1, root / f"out_match_{mode}", force_stdlib=force_stdlib)
            check(f"[{mode}] 2x vs 1x identical -> MATCH", res["verdict"] == "MATCH", str(res))
            check(f"[{mode}] ssim >= 0.99", res["metrics"]["ssim"] >= 0.99, str(res["metrics"]))
            check(f"[{mode}] artifacts written",
                  Path(res["artifacts"]["heatmap"]).is_file()
                  and Path(res["artifacts"]["side_by_side"]).is_file()
                  and Path(res["artifacts"]["metrics"]).is_file())

            # 2. Minor tint within channel tolerance (delta 6 <= 12) -> MATCH
            c_minor = root / f"compose_minor_{mode}.png"
            save_rgb(c_minor, 60, 120, make_solid_with_bar(60, 120, (236, 238, 241), (34, 84, 216)), force_stdlib=force_stdlib)
            res_minor = compare_images(f1, c_minor, root / f"out_minor_{mode}", force_stdlib=force_stdlib)
            check(f"[{mode}] tiny tint within tolerance -> MATCH",
                  res_minor["verdict"] == "MATCH" and res_minor["metrics"]["diff_pixel_pct"] == 0.0,
                  str(res_minor["metrics"]))

            # 3. Missing bottom CTA bar -> MISMATCH with hotspot in bottom-*
            c_bad = root / f"compose_bad_{mode}.png"
            save_rgb(c_bad, 60, 120, make_solid_with_bar(60, 120, (240, 242, 245), None), force_stdlib=force_stdlib)
            res_bad = compare_images(f1, c_bad, root / f"out_bad_{mode}", force_stdlib=force_stdlib)
            check(f"[{mode}] missing bottom CTA -> MISMATCH", res_bad["verdict"] == "MISMATCH", str(res_bad))
            check(f"[{mode}] bottom hotspot detected",
                  bool(res_bad["hotspots"]) and all(h["region"].startswith("bottom-") for h in res_bad["hotspots"]),
                  str(res_bad["hotspots"]))

            # 4. Side-by-side PNG is readable and has width 3*W + 8
            sbs_w, sbs_h, _ = load_rgb(Path(res_bad["artifacts"]["side_by_side"]), force_stdlib=True)
            check(f"[{mode}] side-by-side dimensions exact", sbs_w == 60 * 3 + 8 and sbs_h == 120,
                  f"got {sbs_w}x{sbs_h}")

            # 5. Crop top status bar aligns differing heights cleanly
            f_status = root / f"figma_status_{mode}.png"
            buf_status = bytearray(60 * 140 * 3)
            for y in range(140):
                col = (0, 0, 0) if y < 20 else ((30, 80, 220) if y >= 110 else (240, 242, 245))
                for x in range(60):
                    i = (y * 60 + x) * 3
                    buf_status[i], buf_status[i + 1], buf_status[i + 2] = col
            save_rgb(f_status, 60, 140, buf_status, force_stdlib=force_stdlib)
            res_crop = compare_images(
                f_status, c1, root / f"out_crop_{mode}", crop_top_figma=20, force_stdlib=force_stdlib
            )
            check(f"[{mode}] crop-top-figma aligns status bar -> MATCH",
                  res_crop["verdict"] == "MATCH", str(res_crop))

    print(f"\n{'all self-tests passed' if not failures else f'{len(failures)} failure(s)'}")
    return 1 if failures else 0


def main(argv: list[str]) -> int:
    if "--self-test" in argv:
        return self_test()

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--figma", required=True, help="Figma reference PNG path (supports glob)")
    parser.add_argument("--compose", required=True, help="Rendered Compose screenshot PNG path (supports glob)")
    parser.add_argument("--out", required=True, help="Output directory for metrics.json, diff-heatmap.png, side-by-side.png")
    parser.add_argument("--crop-top-figma", type=int, default=0, help="Top pixels to crop from Figma PNG (e.g. status bar)")
    parser.add_argument("--crop-top-compose", type=int, default=0, help="Top pixels to crop from Compose PNG")
    parser.add_argument("--channel-tolerance", type=int, default=12, help="Per-channel tolerance (0-255, default 12)")
    parser.add_argument("--major-tolerance", type=int, default=40, help="Major per-channel diff threshold (default 40)")
    parser.add_argument("--match-pixel-pct", type=float, default=3.0, help="Max diff pixel %% for MATCH (default 3.0)")
    parser.add_argument("--minor-pixel-pct", type=float, default=10.0, help="Max diff pixel %% for MINOR_DELTA (default 10.0)")
    parser.add_argument("--match-ssim", type=float, default=0.92, help="Min SSIM for MATCH (default 0.92)")
    parser.add_argument("--minor-ssim", type=float, default=0.80, help="Min SSIM for MINOR_DELTA (default 0.80)")
    parser.add_argument("--max-width", type=int, default=720, help="Max comparison width in px (default 720)")
    parser.add_argument("--json", action="store_true", help="Print structured JSON result to stdout")
    parser.add_argument("--fail-on-mismatch", action="store_true", help="Exit 2 when verdict is MISMATCH")
    args = parser.parse_args(argv)

    try:
        figma_path = resolve_single_path(args.figma, "figma")
        compose_path = resolve_single_path(args.compose, "compose")
        result = compare_images(
            figma_path,
            compose_path,
            Path(args.out),
            crop_top_figma=args.crop_top_figma,
            crop_top_compose=args.crop_top_compose,
            channel_tolerance=args.channel_tolerance,
            major_tolerance=args.major_tolerance,
            match_pixel_pct=args.match_pixel_pct,
            minor_pixel_pct=args.minor_pixel_pct,
            match_ssim=args.match_ssim,
            minor_ssim=args.minor_ssim,
            max_width=args.max_width,
        )
    except Exception as exc:
        err = {"error": str(exc)}
        print(json.dumps(err) if args.json else f"compare_figma_screenshot: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        m = result["metrics"]
        print(f"verdict: {result['verdict']}  ssim={m['ssim']}  diff={m['diff_pixel_pct']}%  "
              f"major={m['major_diff_pixel_pct']}%  mae={m['mae']}")
        print(f"side-by-side: {result['artifacts']['side_by_side']}")
        print(f"heatmap:      {result['artifacts']['heatmap']}")
        for h in result["hotspots"]:
            print(f"  hotspot {h['region']}: diff={h['diff_pixel_pct']}% major={h['major_diff_pixel_pct']}%")

    if args.fail_on_mismatch and result["verdict"] == "MISMATCH":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
