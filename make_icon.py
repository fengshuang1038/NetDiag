#!/usr/bin/env python3
"""生成 NetDiag 全套平台图标（v3：雷达核心 / Radar Mesh）。

设计：超椭圆圆角方形 + 亮蓝→深蓝对角渐变 + 顶部青色柔光 + 内高光描边；
主体为白色网络三角拓扑（中心青色核心）与带扫描亮段的雷达环，
表达 IP 存活扫描、端口探测、路由追踪与 Ping 诊断。
小尺寸自动简化元素，Android 8+ 使用自适应图标（渐变背景 + 透明前景）。

输出：
  - app.ico                                    Windows 多尺寸图标
  - icon_preview.png                           512px 预览
  - linux_icons/netdiag-{48,64,128,256}.png    Linux hicolor 图标
  - android/app/src/main/res/...               Android 各密度 + 自适应图标
仅依赖 Pillow 与 NumPy。
"""

from pathlib import Path
import math
import numpy as np
from PIL import Image, ImageDraw

BASE = Path(__file__).resolve().parent
RES = BASE / "android" / "app" / "src" / "main" / "res"
SS = 4  # 超采样倍率


def squircle(size, n=4.3):
    """超椭圆遮罩（Win11 / 现代移动端的平滑圆角方形）。"""
    big = size * SS
    y, x = np.mgrid[0:big, 0:big].astype(np.float32)
    c = (big - 1) / 2.0
    a = big * 0.496
    d = (np.abs(x - c) / a) ** n + (np.abs(y - c) / a) ** n
    alpha = np.clip((1.0 - d) * (a / n) + 0.5, 0.0, 1.0)
    return Image.fromarray((alpha * 255).astype(np.uint8), "L")


def gradient(size, stops, glows=(), vignette=0.0):
    """对角多段渐变 + 径向柔光 + 底部暗角。"""
    big = size * SS
    yy, xx = np.mgrid[0:big, 0:big].astype(np.float32) / max(1, big - 1)
    t = np.clip(xx * 0.42 + yy * 0.58, 0.0, 1.0)
    rgb = np.zeros((big, big, 3), np.float32)
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        m = (t >= p0) & (t <= p1)
        local = np.clip((t[m] - p0) / max(1e-6, p1 - p0), 0.0, 1.0)[..., None]
        rgb[m] = np.array(c0, np.float32) * (1 - local) + np.array(c1, np.float32) * local
    rgb[t < stops[0][0]] = stops[0][1]
    rgb[t > stops[-1][0]] = stops[-1][1]

    for gx, gy, gr, color, strength in glows:
        g = np.exp(-((xx - gx) ** 2 + (yy - gy) ** 2) / (2 * gr * gr)) * strength
        rgb = rgb * (1 - g[..., None]) + np.array(color, np.float32) * g[..., None]

    if vignette:
        v = np.clip((yy - 0.55) / 0.45, 0, 1) ** 1.6 * vignette
        rgb = rgb * (1 - v[..., None])
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


def background(size, simple=False):
    """带超椭圆遮罩与高光内描边的渐变底板。"""
    big = size * SS
    grad = gradient(
        size,
        [(0.0, (24, 130, 255)), (0.55, (14, 88, 214)), (1.0, (8, 48, 132))],
        glows=[(0.22, 0.16, 0.34, (120, 225, 255), 0.32),
               (0.82, 0.88, 0.36, (0, 20, 80), 0.30)],
        vignette=0.12,
    )
    mask = squircle(size)
    out = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    out.paste(grad, (0, 0), mask)

    if not simple and size >= 48:
        pad = max(2, int(big * 0.006))
        inner = squircle(size - pad * 2 / SS)
        inner_full = Image.new("L", (big, big), 0)
        inner_full.paste(inner, (pad, pad))
        ring = Image.new("L", (big, big), 0)
        ring.paste(255, (0, 0), mask)
        rim_a = np.clip(np.asarray(ring, np.int16) - np.asarray(inner_full, np.int16),
                        0, 255).astype(np.float32) * 0.28
        rim = Image.new("RGBA", (big, big), (255, 255, 255, 255))
        rim.putalpha(Image.fromarray(rim_a.astype(np.uint8), "L"))
        out = Image.alpha_composite(out, rim)
    return out


def _circle(d, x, y, r, **kw):
    d.ellipse([x - r, y - r, x + r, y + r], **kw)


def _layer(img, fn):
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    fn(ImageDraw.Draw(ov))
    return Image.alpha_composite(img, ov)


def draw_foreground(canvas, size, simple=False):
    """在 super-sampled 画布上绘制雷达环 + 网络三角拓扑（透明底亦可）。"""
    big = size * SS
    P = lambda v: v * big
    img = canvas.convert("RGBA")
    W = (255, 255, 255, 255)
    CYAN = (125, 240, 255, 255)

    cx, cy = P(0.5), P(0.5)
    rr = P(0.345)
    lw = max(2, int(P(0.032 if simple else 0.026)))

    if not simple and size >= 48:
        def radar_shadow(sd):
            sd.arc([cx - rr + P(0.008), cy - rr + P(0.010),
                    cx + rr + P(0.008), cy + rr + P(0.010)],
                   start=62, end=338, fill=(2, 24, 78, 80), width=lw)
        img = _layer(img, radar_shadow)

    def radar(sd):
        sd.arc([cx - rr, cy - rr, cx + rr, cy + rr],
               start=62, end=338, fill=(255, 255, 255, 205), width=lw)
        if not simple and size >= 48:
            for i in range(26):
                a0 = -22 + i * 3.2
                alpha = int(60 + 195 * (i / 25.0))
                sd.arc([cx - rr, cy - rr, cx + rr, cy + rr],
                       start=a0, end=a0 + 3.8, fill=(140, 245, 255, alpha),
                       width=max(2, int(lw * 0.85)))
            a = math.radians(58)
            hx, hy = cx + rr * math.cos(a), cy + rr * math.sin(a)
            _circle(sd, hx, hy, P(0.036), fill=(165, 250, 255, 115))
            _circle(sd, hx, hy, P(0.020), fill=CYAN)
    img = _layer(img, radar)

    nodes = []
    for ang in (-90, 30, 150):
        a = math.radians(ang)
        nodes.append((cx + P(0.185) * math.cos(a), cy + P(0.185) * math.sin(a)))

    def mesh(sd):
        if not simple and size >= 48:
            for i in range(3):
                sd.line([nodes[i], nodes[(i + 1) % 3]],
                        fill=(255, 255, 255, 105), width=max(2, int(P(0.012))))
        for nx, ny in nodes:
            sd.line([(cx, cy), (nx, ny)], fill=W,
                    width=max(2, int(P(0.022 if simple else 0.020))))
    img = _layer(img, mesh)

    def dots(sd):
        for nx, ny in nodes:
            _circle(sd, nx, ny, P(0.047 if simple else 0.045), fill=W)
        if not simple and size >= 48:
            _circle(sd, cx, cy, P(0.075), fill=(255, 255, 255, 95))
            _circle(sd, cx, cy, P(0.055), fill=(165, 246, 255, 255))
            _circle(sd, cx, cy, P(0.022), fill=W)
        else:
            _circle(sd, cx, cy, P(0.058), fill=(165, 246, 255, 255))
    img = _layer(img, dots)
    return img.resize((size, size), Image.LANCZOS)


def render(size, simple=False):
    return draw_foreground(background(size, simple=simple), size, simple=simple)


def render_adaptive_foreground(size=512):
    """Android 自适应图标前景：透明底，主体在安全区内。"""
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    inner_size = int(size * 0.72)
    inner = Image.new("RGBA", (inner_size * SS, inner_size * SS), (0, 0, 0, 0))
    fg = draw_foreground(inner, inner_size, simple=False)
    canvas.alpha_composite(fg, ((size - inner_size) // 2, (size - inner_size) // 2))
    return canvas


def save_android_icons():
    densities = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
    for density, px in densities.items():
        folder = RES / f"mipmap-{density}"
        folder.mkdir(parents=True, exist_ok=True)
        render(px, simple=(px <= 48)).save(folder / "ic_launcher.png", "PNG")

    anydpi = RES / "mipmap-anydpi-v26"
    anydpi.mkdir(parents=True, exist_ok=True)
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <background android:drawable="@drawable/ic_launcher_background"/>\n'
        '    <foreground android:drawable="@drawable/ic_launcher_foreground"/>\n'
        '</adaptive-icon>\n'
    )
    (anydpi / "ic_launcher.xml").write_text(xml, encoding="utf-8")
    (anydpi / "ic_launcher_round.xml").write_text(xml, encoding="utf-8")

    drawable = RES / "drawable"
    drawable.mkdir(parents=True, exist_ok=True)
    render_adaptive_foreground(512).save(drawable / "ic_launcher_foreground.png", "PNG")
    (drawable / "ic_launcher_background.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<shape xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <gradient\n'
        '        android:angle="135"\n'
        '        android:startColor="#1882FF"\n'
        '        android:centerColor="#0E58D6"\n'
        '        android:endColor="#083084"\n'
        '        android:type="linear"/>\n'
        '</shape>\n', encoding="utf-8")

    values = RES / "values"
    values.mkdir(parents=True, exist_ok=True)
    (values / "ic_launcher_background.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <color name="ic_launcher_background">#0E58D6</color>\n'
        '</resources>\n', encoding="utf-8")


def main():
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    renders = {s: render(s, simple=(s <= 32)) for s, _ in ico_sizes}
    renders[256].save(BASE / "app.ico", format="ICO", sizes=ico_sizes)
    print("Generated:", BASE / "app.ico")

    preview = render(512)
    preview.save(BASE / "icon_preview.png", "PNG")
    print("Preview:", BASE / "icon_preview.png")

    icons = BASE / "linux_icons"
    icons.mkdir(exist_ok=True)
    for s in (48, 64, 128, 256):
        img = renders.get(s) or render(s, simple=(s <= 48))
        img.resize((s, s), Image.LANCZOS).save(icons / f"netdiag-{s}.png", "PNG")
    print("Linux icons:", icons)

    save_android_icons()
    print("Android icons:", RES / "mipmap-*")


if __name__ == "__main__":
    main()
