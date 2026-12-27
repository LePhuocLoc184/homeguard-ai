"""Generate minimalist monochrome HomeGuard shield PNG icons for iPhone PWA & Android."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ICONS_DIR = PROJECT_ROOT / "frontend" / "public" / "icons"


def render_icon(size: int, out_path: Path) -> None:
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded dark obsidian background (#111827) matching HomeGuard Minimalist Console
    radius = int(round(s * 0.22))
    draw.rounded_rectangle(
        [(0, 0), (s - 1, s - 1)],
        radius=radius,
        fill=(17, 24, 39, 255),
    )

    # Crisp geometric shield (#FFFFFF) normalized on 100x100 canvas
    pts = [
        (0.50 * s, 0.20 * s),
        (0.24 * s, 0.31 * s),
        (0.24 * s, 0.50 * s),
        (0.28 * s, 0.63 * s),
        (0.36 * s, 0.74 * s),
        (0.50 * s, 0.84 * s),
        (0.64 * s, 0.74 * s),
        (0.72 * s, 0.63 * s),
        (0.76 * s, 0.50 * s),
        (0.76 * s, 0.31 * s),
        (0.50 * s, 0.20 * s),
    ]
    stroke = max(4, int(round(s * 0.065)))
    draw.line(pts, fill=(255, 255, 255, 255), width=stroke, joint="curve")

    # Inner small active status dot (#34D399) at shield core
    dot_r = int(round(s * 0.075))
    cx, cy = int(round(s * 0.50)), int(round(s * 0.51))
    draw.ellipse(
        [(cx - dot_r, cy - dot_r), (cx + dot_r, cy + dot_r)],
        fill=(52, 211, 153, 255),
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    final_img = img.resize((size, size), Image.Resampling.LANCZOS).convert("RGB")
    final_img.save(out_path, format="PNG", optimize=True)


def main() -> int:
    targets = [
        (180, ICONS_DIR / "apple-touch-icon-180.png"),
        (192, ICONS_DIR / "icon-192.png"),
        (512, ICONS_DIR / "icon-512.png"),
    ]
    for size, path in targets:
        render_icon(size, path)
        print(f"Generated {path.name} ({size}x{size}, {path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
