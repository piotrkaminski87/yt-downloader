"""Generate multi-resolution Windows icons for YouTube Downloader application and installer."""

import os
from pathlib import Path
from PIL import Image, ImageDraw


def create_app_icon(size: int = 512) -> Image.Image:
    """Create a high-resolution app icon: YouTube red squircle with play/download symbol."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.08)
    radius = int(size * 0.22)
    box = [pad, pad, size - pad, size - pad]

    # Outer squircle gradient/shadow simulation
    draw.rounded_rectangle(box, radius=radius, fill=(235, 32, 38, 255))

    # Inner subtle highlight gradient line
    highlight_pad = pad + 4
    draw.rounded_rectangle(
        [highlight_pad, highlight_pad, size - highlight_pad, size - highlight_pad],
        radius=radius - 4,
        outline=(255, 120, 120, 100),
        width=int(size * 0.015),
    )

    # White play triangle in upper-middle
    tri_cx = int(size * 0.50)
    tri_cy = int(size * 0.44)
    tri_w = int(size * 0.22)
    tri_h = int(size * 0.22)

    play_points = [
        (tri_cx - tri_w // 2, tri_cy - tri_h // 2),
        (tri_cx + tri_w // 2, tri_cy),
        (tri_cx - tri_w // 2, tri_cy + tri_h // 2),
    ]
    draw.polygon(play_points, fill=(255, 255, 255, 255))

    # Downward download arrow beneath the play triangle
    arrow_cx = int(size * 0.50)
    arrow_top = int(size * 0.60)
    arrow_bot = int(size * 0.76)
    stem_w = int(size * 0.07)
    head_w = int(size * 0.20)
    bar_h = int(size * 0.04)

    # Arrow stem
    draw.rectangle(
        [arrow_cx - stem_w // 2, arrow_top, arrow_cx + stem_w // 2, arrow_bot - int(size * 0.06)],
        fill=(255, 255, 255, 255),
    )
    # Arrow head
    head_points = [
        (arrow_cx - head_w // 2, arrow_bot - int(size * 0.08)),
        (arrow_cx + head_w // 2, arrow_bot - int(size * 0.08)),
        (arrow_cx, arrow_bot),
    ]
    draw.polygon(head_points, fill=(255, 255, 255, 255))

    # Base tray bar
    tray_top = arrow_bot + int(size * 0.03)
    draw.rounded_rectangle(
        [arrow_cx - head_w // 2, tray_top, arrow_cx + head_w // 2, tray_top + bar_h],
        radius=int(bar_h // 2),
        fill=(255, 255, 255, 255),
    )

    return img


def create_setup_icon(size: int = 512) -> Image.Image:
    """Create a high-resolution installer icon: blue package with installer badge."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.08)
    radius = int(size * 0.22)
    box = [pad, pad, size - pad, size - pad]

    # Royal blue background for setup/installer
    draw.rounded_rectangle(box, radius=radius, fill=(30, 115, 240, 255))

    # Inner subtle highlight outline
    highlight_pad = pad + 4
    draw.rounded_rectangle(
        [highlight_pad, highlight_pad, size - highlight_pad, size - highlight_pad],
        radius=radius - 4,
        outline=(140, 195, 255, 120),
        width=int(size * 0.015),
    )

    # Package / box symbol
    box_w = int(size * 0.44)
    box_h = int(size * 0.36)
    box_cx = int(size * 0.50)
    box_cy = int(size * 0.44)

    draw.rounded_rectangle(
        [box_cx - box_w // 2, box_cy - box_h // 2, box_cx + box_w // 2, box_cy + box_h // 2],
        radius=int(size * 0.04),
        fill=(255, 255, 255, 255),
    )

    # Package box tape / flap
    tape_w = int(box_w * 0.30)
    draw.rectangle(
        [box_cx - tape_w // 2, box_cy - box_h // 2, box_cx + tape_w // 2, box_cy + box_h // 2],
        fill=(220, 230, 245, 255),
    )

    # Red YouTube badge circle in bottom-right corner
    badge_r = int(size * 0.16)
    badge_cx = int(size * 0.72)
    badge_cy = int(size * 0.72)

    draw.ellipse(
        [badge_cx - badge_r, badge_cy - badge_r, badge_cx + badge_r, badge_cy + badge_r],
        fill=(235, 32, 38, 255),
        outline=(255, 255, 255, 255),
        width=int(size * 0.02),
    )

    # Play triangle inside badge
    tri_w = int(badge_r * 0.75)
    tri_h = int(badge_r * 0.75)
    tri_pts = [
        (badge_cx - tri_w // 3, badge_cy - tri_h // 2),
        (badge_cx + tri_w * 2 // 3, badge_cy),
        (badge_cx - tri_w // 3, badge_cy + tri_h // 2),
    ]
    draw.polygon(tri_pts, fill=(255, 255, 255, 255))

    return img


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    assets_dir = root / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]

    print("Generating app_icon.ico...")
    app_img = create_app_icon(512)
    app_ico_path = assets_dir / "app_icon.ico"
    app_img.save(app_ico_path, format="ICO", sizes=sizes)
    print(f"Created: {app_ico_path} ({app_ico_path.stat().st_size} bytes)")

    print("Generating setup_icon.ico...")
    setup_img = create_setup_icon(512)
    setup_ico_path = assets_dir / "setup_icon.ico"
    setup_img.save(setup_ico_path, format="ICO", sizes=sizes)
    print(f"Created: {setup_ico_path} ({setup_ico_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
