#!/usr/bin/env python3
"""Offline fixed-script renderer for `hand-drawn-clock-photo` (p03 · 手绘时钟).

Generates a single 1080x1440 (3:4) PNG:
  - Full-bleed EXIF-transposed photo with atmospheric 22% dark tint (#131017) + gentle vignette.
  - Supersampled hand-drawn slightly wobbly rounded-square (organic apple-squircle) clock frame
    in sky cyan (#5fc7ed) with top flick/stem, round caps/joins, and deterministic organic wobble.
  - Hand-drawn playful yellow clock numbers 1..12 (#f3fc88) rendered as monoline hand-sketched
    vector strokes around the rounded-square perimeter.
  - Accurate clock hands pivoted at center (540, 681) for customizable HH:MM (default "10:40"):
    hour hand (30*(h%12) + 0.5*m) and slender minute hand (6*m) with open-V arrow tip and
    sky-cyan center dot (#59c8f0).
  - Crisp white handwritten signature at bottom ("TickTape" default, y~1368, 86% alpha).
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None

SKILL_ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = SKILL_ROOT / "assets" / "fonts"

# Hand-drawn monoline vector strokes for digits 0-9 in normalized [0..1] x [0..1] glyph box
DIGIT_STROKES: dict[str, list[list[tuple[float, float]]]] = {
    "0": [
        [
            (0.52, 0.04), (0.24, 0.14), (0.14, 0.48), (0.22, 0.84),
            (0.50, 0.96), (0.78, 0.84), (0.86, 0.48), (0.76, 0.14), (0.50, 0.04),
        ]
    ],
    "1": [
        [(0.28, 0.22), (0.54, 0.04), (0.53, 0.96)],
    ],
    "2": [
        [
            (0.18, 0.24), (0.34, 0.06), (0.64, 0.05), (0.80, 0.22),
            (0.76, 0.44), (0.48, 0.68), (0.16, 0.94), (0.84, 0.93),
        ]
    ],
    "3": [
        [
            (0.20, 0.16), (0.48, 0.04), (0.76, 0.16), (0.74, 0.36), (0.44, 0.48),
            (0.76, 0.58), (0.82, 0.78), (0.64, 0.95), (0.30, 0.95), (0.16, 0.82),
        ]
    ],
    "4": [
        [(0.68, 0.05), (0.16, 0.64), (0.86, 0.62)],
        [(0.68, 0.05), (0.67, 0.96)],
    ],
    "5": [
        [(0.80, 0.06), (0.26, 0.08), (0.22, 0.44), (0.52, 0.40), (0.78, 0.54), (0.80, 0.78), (0.58, 0.95), (0.24, 0.92), (0.16, 0.80)],
    ],
    "6": [
        [
            (0.72, 0.06), (0.38, 0.22), (0.18, 0.58), (0.22, 0.86),
            (0.50, 0.96), (0.78, 0.84), (0.80, 0.60), (0.58, 0.46), (0.24, 0.54),
        ]
    ],
    "7": [
        [(0.16, 0.08), (0.84, 0.06), (0.56, 0.52), (0.38, 0.96)],
    ],
    "8": [
        [
            (0.52, 0.48), (0.24, 0.34), (0.24, 0.14), (0.50, 0.04),
            (0.76, 0.14), (0.74, 0.34), (0.48, 0.48), (0.20, 0.64),
            (0.20, 0.86), (0.50, 0.96), (0.80, 0.86), (0.80, 0.64), (0.50, 0.48),
        ]
    ],
    "9": [
        [
            (0.78, 0.38), (0.56, 0.52), (0.26, 0.46), (0.18, 0.24),
            (0.38, 0.05), (0.68, 0.08), (0.80, 0.28), (0.76, 0.60), (0.56, 0.86), (0.34, 0.96),
        ]
    ],
}

# Hand-tuned clock numeral positions relative to dial (cx, cy) scaled by (rx, ry), neatly tucked inside squircle rim
NUMERAL_LAYOUT: list[tuple[str, float, float]] = [
    ("12",  0.00, -0.79),
    ("1",   0.44, -0.79),
    ("2",   0.79, -0.49),
    ("3",   0.83, -0.02),
    ("4",   0.79,  0.46),
    ("5",   0.45,  0.81),
    ("6",  -0.01,  0.79),
    ("7",  -0.46,  0.81),
    ("8",  -0.80,  0.46),
    ("9",  -0.83, -0.02),
    ("10", -0.78, -0.49),
    ("11", -0.43, -0.79),
]


def emit_json(payload: dict[str, Any], exit_code: int) -> int:
    print(json.dumps(payload, ensure_ascii=False))
    return exit_code


def fail(code: str, message: str, remedy: str, details: dict[str, Any] | None = None) -> int:
    return emit_json(
        {
            "status": "failed",
            "error": {
                "code": code,
                "message": message,
                "remedy": remedy,
                "details": details or {},
            },
        },
        1,
    )


def parse_hex_color(value: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    if not isinstance(value, str):
        return fallback
    s = value.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return fallback


def contains_cjk(text: str) -> bool:
    for ch in text:
        cp = ord(ch)
        if (
            0x4E00 <= cp <= 0x9FFF
            or 0x3400 <= cp <= 0x4DBF
            or 0x3000 <= cp <= 0x303F
            or 0xFF00 <= cp <= 0xFFEF
        ):
            return True
    return False


def load_signature_font(text: str, size: int) -> tuple[ImageFont.FreeTypeFont, bool]:
    if contains_cjk(text):
        candidates = [
            FONTS_DIR / "ZCOOLKuaiLe-Regular.ttf",
            FONTS_DIR / "Schoolbell-Regular.ttf",
            FONTS_DIR / "IndieFlower-Regular.ttf",
        ]
    else:
        candidates = [
            FONTS_DIR / "Schoolbell-Regular.ttf",
            FONTS_DIR / "IndieFlower-Regular.ttf",
            FONTS_DIR / "ZCOOLKuaiLe-Regular.ttf",
        ]
    for path in candidates:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), max(12, int(size))), True
            except OSError:
                continue
    return ImageFont.load_default(), False


def cover_crop(img: Image.Image, target_w: int, target_h: int, focus: tuple[float, float]) -> Image.Image:
    src_w, src_h = img.size
    fx = float(np.clip(focus[0], 0.0, 1.0))
    fy = float(np.clip(focus[1], 0.0, 1.0))
    scale = max(target_w / src_w, target_h / src_h)
    crop_w = min(src_w, int(round(target_w / scale)))
    crop_h = min(src_h, int(round(target_h / scale)))
    x0 = int(round(np.clip(fx * src_w - crop_w / 2.0, 0.0, max(0.0, src_w - crop_w))))
    y0 = int(round(np.clip(fy * src_h - crop_h / 2.0, 0.0, max(0.0, src_h - crop_h))))
    return img.crop((x0, y0, x0 + crop_w, y0 + crop_h)).resize((target_w, target_h), Image.Resampling.LANCZOS)


def parse_time_hhmm(raw: str) -> tuple[int, int]:
    m = re.match(r"^\s*(\d{1,2})\s*[:：]\s*(\d{2})\s*$", raw)
    if not m:
        raise ValueError(f"Time '{raw}' must match HH:MM (e.g., '10:40').")
    hh = int(m.group(1))
    mm = int(m.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError(f"Time '{raw}' out of valid range (hours 0-23, minutes 0-59).")
    return hh, mm


def catmull_rom(pts: list[tuple[float, float]], steps: int = 12) -> list[tuple[float, float]]:
    if len(pts) < 2:
        return pts
    if len(pts) == 2:
        p0, p1 = pts
        return [(p0[0] + (p1[0] - p0[0]) * i / steps, p0[1] + (p1[1] - p0[1]) * i / steps) for i in range(steps + 1)]
    ext = [pts[0]] + pts + [pts[-1]]
    out: list[tuple[float, float]] = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for s in range(steps):
            t = s / float(steps)
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2.0 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2.0 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    out.append(pts[-1])
    return out


def draw_round_polyline(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    color: tuple[int, int, int, int],
    width: float,
) -> None:
    if len(pts) < 2:
        return
    iw = max(1, int(round(width)))
    draw.line(pts, fill=color, width=iw, joint="curve")
    r = width * 0.5
    for px, py in (pts[0], pts[-1]):
        draw.ellipse([px - r, py - r, px + r, py + r], fill=color)


def apply_atmospheric_tint(
    photo: Image.Image, tint_rgb: tuple[int, int, int], tint_alpha: float
) -> Image.Image:
    arr = np.asarray(photo, dtype=np.float32)
    h, w, _ = arr.shape
    a = float(np.clip(tint_alpha, 0.0, 0.65))
    tint = np.array(tint_rgb, dtype=np.float32)[None, None, :]
    blended = arr * (1.0 - a) + tint * a

    # Gentle radial vignette to give hand-drawn lines extra crispness at edges
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = (xx - w * 0.5) / (w * 0.58)
    yn = (yy - h * 0.48) / (h * 0.58)
    rad2 = xn * xn + yn * yn
    vig = np.clip(1.0 - 0.14 * np.clip(rad2 - 0.25, 0.0, 1.5), 0.78, 1.0)
    blended *= vig[:, :, None]
    return Image.fromarray(np.clip(blended, 0.0, 255.0).astype(np.uint8), mode="RGB")


def build_squircle_clock_frame(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    rng: np.random.Generator,
    n_pts: int = 240,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Generate an organic hand-drawn rounded-square / apple-clock perimeter + top stem flick."""
    # Random deterministic harmonic phases for natural hand wobble
    ph = rng.uniform(0.0, 2.0 * math.pi, size=4)
    p = 3.10  # soft rounded-square superellipse exponent
    ring: list[tuple[float, float]] = []
    top_center_pt = (cx, cy - ry)

    for i in range(n_pts + 1):
        # Start near top-center (-pi/2) and go full circle cleanly
        ang = -math.pi / 2.0 + (i / float(n_pts)) * 2.0 * math.pi
        ca = math.cos(ang)
        sa = math.sin(ang)
        denom = (abs(ca) ** p + abs(sa) ** p) ** (1.0 / p)
        ux = ca / denom
        uy = sa / denom

        # Subtle organic apple-like dip at top-center (around ang = -pi/2) & gentle dip at bottom
        d_top = math.atan2(math.sin(ang + math.pi / 2.0), math.cos(ang + math.pi / 2.0))
        top_dimple = math.exp(-(d_top / 0.28) ** 2) * (ry * 0.036)
        d_bot = math.atan2(math.sin(ang - math.pi / 2.0), math.cos(ang - math.pi / 2.0))
        bot_dimple = math.exp(-(d_bot / 0.34) ** 2) * (ry * 0.014)

        # Deterministic smooth low-frequency hand wobble
        wobble = (
            math.sin(3.0 * ang + ph[0]) * 3.8
            + math.sin(5.0 * ang + ph[1]) * 2.4
            + math.sin(8.0 * ang + ph[2]) * 1.4
            + math.sin(13.0 * ang + ph[3]) * 0.7
        ) * (rx / 440.0)

        px = cx + ux * (rx + wobble)
        py = cy + uy * (ry + wobble) + (top_dimple if sa < 0 else -bot_dimple)
        ring.append((px, py))
        if i == 0:
            top_center_pt = (px, py)

    # Charming hand-drawn curved stem flick rising upward-right from top dimple (matches p03.jpg)
    tx, ty = top_center_pt
    stem_ctrl = [
        (tx - rx * 0.005, ty + ry * 0.008),
        (tx + rx * 0.012, ty - ry * 0.048),
        (tx + rx * 0.048, ty - ry * 0.105),
        (tx + rx * 0.092, ty - ry * 0.145),
    ]
    stem = catmull_rom(stem_ctrl, steps=10)
    return ring, stem


def draw_hand_drawn_numeral(
    draw: ImageDraw.ImageDraw,
    text: str,
    cx: float,
    cy: float,
    glyph_h: float,
    stroke_w: float,
    color: tuple[int, int, int, int],
    rng: np.random.Generator,
    ss: int,
) -> None:
    glyph_w = glyph_h * 0.56
    gap = glyph_h * 0.14
    total_w = len(text) * glyph_w + max(0, len(text) - 1) * gap
    start_x = cx - total_w / 2.0
    top_y = cy - glyph_h / 2.0

    for idx, ch in enumerate(text):
        strokes = DIGIT_STROKES.get(ch, [])
        gx = start_x + idx * (glyph_w + gap)
        # Slight playful per-digit slant/offset
        tilt = float(rng.uniform(-0.045, 0.045))
        dy_j = float(rng.uniform(-0.025, 0.025)) * glyph_h
        for stroke in strokes:
            wobbled: list[tuple[float, float]] = []
            for nx, ny in stroke:
                jx = float(rng.normal(0.0, 0.012)) * glyph_w
                jy = float(rng.normal(0.0, 0.012)) * glyph_h
                px = gx + (nx + (0.5 - ny) * tilt) * glyph_w + jx
                py = top_y + ny * glyph_h + dy_j + jy
                wobbled.append((px * ss, py * ss))
            smooth = catmull_rom(wobbled, steps=10)
            draw_round_polyline(draw, smooth, color, stroke_w * ss)


def draw_clock_hands(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    hour: int,
    minute: int,
    dial_scale: float,
    w_scale: float,
    hand_color: tuple[int, int, int, int],
    pivot_color: tuple[int, int, int, int],
    hand_mode: str,
    rng: np.random.Generator,
    ss: int,
) -> None:
    # Angles in radians where 0 = 12 o'clock (pointing straight up), clockwise positive
    if hand_mode == "step":
        hour_deg = 30.0 * (hour % 12)
    else:
        hour_deg = 30.0 * (hour % 12) + 0.5 * minute
    min_deg = 6.0 * minute

    def hand_polyline(deg: float, length: float, back_tail: float = 0.0) -> tuple[list[tuple[float, float]], tuple[float, float], float]:
        rad = math.radians(deg - 90.0)
        dx, dy = math.cos(rad), math.sin(rad)
        nx, ny = -dy, dx  # perpendicular for subtle hand-drawn bow
        bow = float(rng.uniform(-3.0, 3.0)) * w_scale
        p0 = ((cx - dx * back_tail) * ss, (cy - dy * back_tail) * ss)
        p1 = ((cx + dx * length * 0.48 + nx * bow) * ss, (cy + dy * length * 0.48 + ny * bow) * ss)
        p2 = ((cx + dx * length) * ss, (cy + dy * length) * ss)
        return catmull_rom([p0, p1, p2], steps=12), (cx + dx * length, cy + dy * length), rad

    # Hour hand: thicker & shorter (~178px at 1080W)
    hour_len = 178.0 * dial_scale * w_scale
    hour_w = 9.5 * w_scale
    h_pts, _, _ = hand_polyline(hour_deg, hour_len, back_tail=10.0 * w_scale)
    draw_round_polyline(draw, h_pts, hand_color, hour_w * ss)

    # Minute hand: slender & longer (~262px at 1080W) with cute open-V arrow tip
    min_len = 262.0 * dial_scale * w_scale
    min_w = 5.6 * w_scale
    m_pts, (tip_x, tip_y), m_rad = hand_polyline(min_deg, min_len, back_tail=14.0 * w_scale)
    draw_round_polyline(draw, m_pts, hand_color, min_w * ss)

    # Open-V arrow barbs pointing backward from minute tip
    barb_len = 25.0 * dial_scale * w_scale
    for side in (-1.0, 1.0):
        b_ang = m_rad + math.pi + side * math.radians(33.0)
        bx = tip_x + math.cos(b_ang) * barb_len
        by = tip_y + math.sin(b_ang) * barb_len
        barb = catmull_rom(
            [(tip_x * ss, tip_y * ss), ((0.5 * (tip_x + bx)) * ss, (0.5 * (tip_y + by)) * ss), (bx * ss, by * ss)],
            steps=6,
        )
        draw_round_polyline(draw, barb, hand_color, min_w * 0.96 * ss)

    # Sky-cyan slightly organic center pivot dot (#59c8f0)
    pr = 15.5 * w_scale * ss
    draw.ellipse([cx * ss - pr, cy * ss - pr, cx * ss + pr, cy * ss + pr], fill=pivot_color)
    # Soft pale highlight inside pivot dot
    hr = pr * 0.36
    draw.ellipse(
        [cx * ss - pr * 0.38 - hr, cy * ss - pr * 0.38 - hr, cx * ss - pr * 0.38 + hr, cy * ss - pr * 0.38 + hr],
        fill=(220, 248, 255, 165),
    )


def load_config(args: argparse.Namespace) -> dict[str, Any]:
    if args.config_json:
        return json.loads(args.config_json)
    if args.config:
        if args.config == "-":
            return json.load(sys.stdin)
        return json.loads(Path(args.config).read_text(encoding="utf-8"))
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="Render hand-drawn-clock-photo (p03) PNG.")
    parser.add_argument("--out", required=True, help="Output directory path (relative to workspace).")
    parser.add_argument("--config-json", default="", help="Inline JSON configuration string.")
    parser.add_argument("--config", default="", help="Path to JSON config file or '-' for stdin.")
    args = parser.parse_args()

    try:
        cfg = load_config(args)
    except Exception as exc:
        return fail("INVALID_CONFIG_JSON", f"Failed to parse JSON config: {exc}", "Provide valid JSON via --config-json.")

    if not isinstance(cfg, dict):
        return fail("INVALID_CONFIG_TYPE", "Configuration root must be a JSON object.", "Pass a JSON object.")

    photo_raw = ""
    if isinstance(cfg.get("photos"), list) and cfg["photos"]:
        photo_raw = str(cfg["photos"][0]).strip()
    elif isinstance(cfg.get("photo"), str):
        photo_raw = cfg["photo"].strip()
    if not photo_raw:
        return fail("MISSING_PHOTO", "Input photo path is required.", "Pass `photos: [\"path/to/photo.jpg\"]`.")

    cwd = Path.cwd()
    photo_path = Path(photo_raw)
    if not photo_path.is_absolute():
        photo_path = cwd / photo_path
    if not photo_path.is_file():
        return fail(
            "PHOTO_NOT_FOUND",
            f"Photo file does not exist: {photo_raw}",
            "Upload the photo to the workspace and pass its real relative path.",
            {"path": photo_raw},
        )

    try:
        src_img = ImageOps.exif_transpose(Image.open(photo_path)).convert("RGB")
    except Exception as exc:
        return fail("PHOTO_DECODE_ERROR", f"Cannot decode input image: {exc}", "Provide a valid JPEG/PNG/WebP image.")

    # Parse signature & HH:MM time (static — never reads system clock)
    signature = "TickTape"
    time_str = "10:40"
    raw_text = cfg.get("text")
    if isinstance(raw_text, list):
        if len(raw_text) >= 1 and str(raw_text[0]).strip():
            signature = str(raw_text[0]).strip()
        if len(raw_text) >= 2 and str(raw_text[1]).strip():
            time_str = str(raw_text[1]).strip()
    if isinstance(cfg.get("signature"), str) and cfg["signature"].strip():
        signature = cfg["signature"].strip()
    if isinstance(cfg.get("time"), str) and cfg["time"].strip():
        time_str = cfg["time"].strip()

    try:
        hour, minute = parse_time_hhmm(time_str)
    except ValueError as exc:
        return fail("INVALID_TIME_FORMAT", str(exc), "Provide time in 24h/12h HH:MM format such as \"10:40\".")

    w = max(540, min(2160, int(cfg.get("width", 1080))))
    h = max(720, min(2880, int(cfg.get("height", 1440))))
    w_scale = w / 1080.0
    h_scale = h / 1440.0

    raw_focus = cfg.get("focus", [0.50, 0.50])
    focus = (0.50, 0.50)
    if isinstance(raw_focus, (list, tuple)) and len(raw_focus) >= 2:
        if isinstance(raw_focus[0], (list, tuple)) and len(raw_focus[0]) >= 2:
            focus = (float(raw_focus[0][0]), float(raw_focus[0][1]))
        else:
            focus = (float(raw_focus[0]), float(raw_focus[1]))

    # Dial center & scale
    cx, cy = 540.0 * w_scale, 681.0 * h_scale
    raw_center = cfg.get("dial_center", cfg.get("dialCenter"))
    if isinstance(raw_center, (list, tuple)) and len(raw_center) >= 2:
        v0, v1 = float(raw_center[0]), float(raw_center[1])
        if 0.0 <= v0 <= 1.0 and 0.0 <= v1 <= 1.0:
            cx, cy = v0 * w, v1 * h
        else:
            cx, cy = v0 * w_scale, v1 * h_scale

    dial_scale = float(np.clip(float(cfg.get("dial_scale", cfg.get("dialScale", 1.0))), 0.65, 1.25))
    tint_alpha = float(cfg.get("tint_alpha", 0.22))
    hand_mode = str(cfg.get("hand_mode", cfg.get("handMode", "continuous"))).strip().lower()
    seed = int(cfg.get("seed", 303))
    rng = np.random.default_rng(seed)

    pal = cfg.get("stroke_palette", cfg.get("strokePalette", cfg.get("palette", {})))
    if not isinstance(pal, dict):
        pal = {}
    frame_rgb = parse_hex_color(str(pal.get("frame", "#5fc7ed")), (95, 199, 237))
    num_rgb = parse_hex_color(str(pal.get("numbers", "#f3fc88")), (243, 252, 136))
    hand_rgb = parse_hex_color(str(pal.get("hands", "#f3fc88")), (243, 252, 136))
    pivot_rgb = parse_hex_color(str(pal.get("pivot", "#59c8f0")), (89, 200, 240))
    sig_rgb = parse_hex_color(str(pal.get("signature", "#ffffff")), (255, 255, 255))
    tint_rgb = parse_hex_color(str(pal.get("tint", "#131017")), (19, 16, 23))

    # 1. Cover-crop photo + 22% dark tint & gentle vignette
    base = cover_crop(src_img, w, h, focus)
    tinted = apply_atmospheric_tint(base, tint_rgb, tint_alpha)
    canvas = tinted.convert("RGBA")

    # 2. Supersampled (3x) hand-drawn clock overlay (frame + numerals + hands + pivot)
    ss = 3
    rx = 442.0 * dial_scale * w_scale
    ry = 424.0 * dial_scale * h_scale

    # Render subtle dark drop shadow layer first for legibility over bright skies/highlights
    ink_hi = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    idraw = ImageDraw.Draw(ink_hi)

    ring_pts, stem_pts = build_squircle_clock_frame(cx, cy, rx, ry, rng)
    frame_w = 5.4 * w_scale
    ring_hi = [(px * ss, py * ss) for px, py in ring_pts]
    stem_hi = [(px * ss, py * ss) for px, py in stem_pts]
    draw_round_polyline(idraw, ring_hi, (*frame_rgb, 242), frame_w * ss)
    draw_round_polyline(idraw, stem_hi, (*frame_rgb, 240), frame_w * 0.92 * ss)

    # Hand-drawn yellow clock numerals 1..12 around the rounded-square perimeter
    glyph_h = 84.0 * dial_scale * w_scale
    num_w = 4.6 * w_scale
    for label, nx, ny in NUMERAL_LAYOUT:
        px = cx + nx * rx
        py = cy + ny * ry
        draw_hand_drawn_numeral(
            idraw, label, px, py, glyph_h=glyph_h, stroke_w=num_w, color=(*num_rgb, 248), rng=rng, ss=ss
        )

    # Accurate clock hands + sky-cyan pivot dot
    draw_clock_hands(
        idraw,
        cx=cx,
        cy=cy,
        hour=hour,
        minute=minute,
        dial_scale=dial_scale,
        w_scale=w_scale,
        hand_color=(*hand_rgb, 250),
        pivot_color=(*pivot_rgb, 255),
        hand_mode=hand_mode,
        rng=rng,
        ss=ss,
    )

    ink_img = ink_hi.resize((w, h), Image.Resampling.LANCZOS)

    # Soft dark halo behind all strokes so pastel cyan/yellow lines remain luminous on any background
    shadow_alpha = ink_img.getchannel("A").filter(ImageFilter.GaussianBlur(radius=3.2 * w_scale))
    sh_arr = np.zeros((h, w, 4), dtype=np.uint8)
    sh_arr[:, :, 0] = 10
    sh_arr[:, :, 1] = 12
    sh_arr[:, :, 2] = 16
    sh_arr[:, :, 3] = np.clip(np.asarray(shadow_alpha, dtype=np.float32) * 0.42, 0.0, 255.0).astype(np.uint8)
    canvas.alpha_composite(Image.fromarray(sh_arr, mode="RGBA"), dest=(0, int(round(2 * h_scale))))
    canvas.alpha_composite(ink_img, dest=(0, 0))

    # 3. Crisp white handwritten signature at bottom (y~1368, 86% alpha)
    glyph_ok = True
    if signature:
        sig_fs = int(round(38.0 * w_scale))
        sig_font, ok = load_signature_font(signature, sig_fs)
        glyph_ok = ok
        tmp_d = ImageDraw.Draw(canvas)
        bb = tmp_d.textbbox((0, 0), signature, font=sig_font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        while sig_fs > 14 and tw > w * 0.72:
            sig_fs -= 2
            sig_font, ok = load_signature_font(signature, sig_fs)
            bb = tmp_d.textbbox((0, 0), signature, font=sig_font)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]

        sig_pad = 14
        sig_layer = Image.new("RGBA", (tw + sig_pad * 2, th + sig_pad * 2), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sig_layer)
        sd.text((sig_pad - bb[0], sig_pad - bb[1] + 2), signature, font=sig_font, fill=(10, 12, 16, 110))
        sig_shadow = sig_layer.filter(ImageFilter.GaussianBlur(radius=3.0))

        sig_fg = Image.new("RGBA", (tw + sig_pad * 2, th + sig_pad * 2), (0, 0, 0, 0))
        sfd = ImageDraw.Draw(sig_fg)
        sfd.text((sig_pad - bb[0], sig_pad - bb[1]), signature, font=sig_font, fill=(*sig_rgb, 219))  # ~86% alpha

        dest_x = int(round(w * 0.5 - tw / 2.0 - sig_pad))
        dest_y = int(round(1368.0 * h_scale - sig_pad))
        # Clamp safely inside bottom margin
        dest_y = min(dest_y, h - th - sig_pad - int(round(18 * h_scale)))
        canvas.alpha_composite(sig_shadow, dest=(dest_x, dest_y))
        canvas.alpha_composite(sig_fg, dest=(dest_x, dest_y))

    # 4. Save single final PNG
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = cwd / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_name = str(cfg.get("output_name", "hand_drawn_clock_photo.png")).strip() or "hand_drawn_clock_photo.png"
    if not out_name.lower().endswith(".png"):
        out_name += ".png"
    out_path = out_dir / out_name
    canvas.convert("RGB").save(out_path, format="PNG", optimize=True)

    try:
        rel_out = out_path.resolve().relative_to(cwd.resolve()).as_posix()
    except ValueError:
        rel_out = out_path.as_posix()

    return emit_json(
        {
            "status": "success",
            "artifact": {
                "relative_path": rel_out,
                "format": "png",
                "width": w,
                "height": h,
            },
            "checks": {
                "glyph_coverage": "ok" if glyph_ok else "fallback",
                "external_network_urls": 0,
            },
            "visual_review": "not_performed",
        },
        0,
    )


if __name__ == "__main__":
    sys.exit(main())
