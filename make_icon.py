#!/usr/bin/env python3
"""生成 NetDiag 软件图标（多尺寸 ICO + 预览 PNG）。

设计（Win11 Fluent 风格）：明亮蓝渐变圆角方形背景 + 放大镜 + 镜片内网络节点，
呼应"网络诊断 / 扫描 / 追踪"主题。仅依赖 Pillow，超采样绘制，各尺寸单独渲染。
"""

from pathlib import Path
from PIL import Image, ImageDraw

BASE = Path(__file__).resolve().parent
S = 1024                 # 超采样画布尺寸


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(len(a)))


def rounded_rect_mask(size, radius):
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return mask


def draw_icon():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # --- 背景：Win11 明亮蓝对角渐变圆角方形 ---
    top = (0, 120, 212)       # #0078D4  Win11 默认强调蓝
    bottom = (0, 90, 158)     # #005A9E  深一档
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        for_x = S - 1
        t = (y / (S - 1)) * 0.75 + 0.12
        color = lerp(top, bottom, t)
        gd.line([(0, y), (for_x, y)], fill=color + (255,))
    radius = int(S * 0.23)
    bg = Image.composite(grad, Image.new("RGBA", (S, S), (0, 0, 0, 0)),
                         rounded_rect_mask(S, radius))
    # 左上角柔和高光：多层递减椭圆叠加，避免生硬边界
    hi = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)
    for layer in range(14):
        inset = layer * int(S * 0.022)
        alpha = int(26 * (1 - layer / 14))
        hd.ellipse(
            [-S // 3 + inset, -S // 3 + inset, S // 2 - inset, S // 2 - inset],
            fill=(255, 255, 255, alpha),
        )
    bg = Image.alpha_composite(bg, hi)
    bg.putalpha(Image.composite(bg.getchannel("A"), Image.new("L", (S, S), 0),
                                rounded_rect_mask(S, radius)))
    img = Image.alpha_composite(img, bg)

    d = ImageDraw.Draw(img, "RGBA")
    white = (255, 255, 255, 255)

    # --- 放大镜 ---
    cx, cy = int(S * 0.455), int(S * 0.425)   # 镜圈中心略偏左上
    r = int(S * 0.205)                         # 镜圈半径
    ring_w = int(S * 0.038)                    # 镜圈线宽

    # 手柄：从镜圈右下 45° 方向延伸，圆头粗线
    import math
    a = math.radians(45)
    hx0 = cx + r * math.cos(a) - int(S * 0.01)
    hy0 = cy + r * math.sin(a) - int(S * 0.01)
    hx1 = cx + int(S * 0.235)
    hy1 = cy + int(S * 0.235)
    d.line([(hx0, hy0), (hx1, hy1)], fill=white, width=int(S * 0.062))
    rad = int(S * 0.031)
    d.ellipse([hx0 - rad, hy0 - rad, hx0 + rad, hy0 + rad], fill=white)
    d.ellipse([hx1 - rad, hy1 - rad, hx1 + rad, hy1 + rad], fill=white)

    # 镜圈
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=white, width=ring_w)

    # --- 镜片内的网络节点与连线 ---
    # 三个节点构成三角网络，居中放在镜片内
    node_r = int(S * 0.030)
    nodes = [
        (cx - int(S * 0.070), cy - int(S * 0.055)),
        (cx + int(S * 0.075), cy - int(S * 0.030)),
        (cx + int(S * 0.005), cy + int(S * 0.080)),
    ]
    line_w = int(S * 0.014)
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            d.line([nodes[i], nodes[j]], fill=(255, 255, 255, 210), width=line_w)
    for nx, ny in nodes:
        # 节点外圈光晕
        d.ellipse([nx - node_r * 2, ny - node_r * 2, nx + node_r * 2, ny + node_r * 2],
                  fill=(255, 255, 255, 70))
        d.ellipse([nx - node_r, ny - node_r, nx + node_r, ny + node_r], fill=white)

    base = img.resize((256, 256), Image.LANCZOS)
    return base


def main():
    base = draw_icon()

    preview = base.resize((512, 512), Image.LANCZOS)
    preview.save(BASE / "icon_preview.png")

    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    base.save(BASE / "app.ico", format="ICO", sizes=sizes)
    print("Generated:", BASE / "app.ico")
    print("Preview:", BASE / "icon_preview.png")


if __name__ == "__main__":
    main()
