# -*- coding: utf-8 -*-
"""生成应用图标 assets/icon.ico（多尺寸）。"""
import os

from PIL import Image, ImageDraw

S = 1024
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "assets")


def build() -> Image.Image:
    # 圆角遮罩
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, S - 1, S - 1], radius=int(S * 0.235), fill=255
    )

    # 垂直渐变底：蓝 -> 紫
    grad = Image.new("RGB", (1, S))
    for y in range(S):
        t = y / (S - 1)
        r = int(0x33 + (0x8b - 0x33) * t)
        g = int(0x66 + (0x5c - 0x66) * t)
        b = int(0xe6 + (0xf6 - 0xe6) * t)
        grad.putpixel((0, y), (r, g, b))
    grad = grad.resize((S, S))

    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0))
    img.putalpha(mask)

    d = ImageDraw.Draw(img)
    white = (255, 255, 255, 245)
    lw = int(S * 0.062)  # 线宽
    head = int(S * 0.085)  # 箭头头部半高

    # 上箭头：左 -> 右
    y1 = int(S * 0.395)
    x_from, x_to = int(S * 0.245), int(S * 0.735)
    d.line([(x_from, y1), (x_to - head * 0.35, y1)], fill=white, width=lw)
    d.polygon(
        [(x_to, y1), (x_to - head * 1.25, y1 - head), (x_to - head * 1.25, y1 + head)],
        fill=white,
    )

    # 下箭头：右 -> 左
    y2 = int(S * 0.605)
    x_from2, x_to2 = int(S * 0.755), int(S * 0.265)
    d.line([(x_from2, y2), (x_to2 + head * 0.35, y2)], fill=white, width=lw)
    d.polygon(
        [(x_to2, y2), (x_to2 + head * 1.25, y2 - head), (x_to2 + head * 1.25, y2 + head)],
        fill=white,
    )
    return img


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    img = build()
    png_path = os.path.join(OUT_DIR, "icon.png")
    img.resize((512, 512), Image.LANCZOS).save(png_path)

    ico_path = os.path.join(OUT_DIR, "icon.ico")
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)]
    img.save(ico_path, format="ICO", sizes=sizes)
    print("wrote", png_path, os.path.getsize(png_path), "bytes")
    print("wrote", ico_path, os.path.getsize(ico_path), "bytes")


if __name__ == "__main__":
    main()
