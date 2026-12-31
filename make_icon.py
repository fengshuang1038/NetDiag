#!/usr/bin/env python3
"""生成 NetDiag 全套平台图标（Win11 Fluent 风格 v2）。

设计：亮蓝→深蓝对角渐变圆角方形 + 顶部柔光与内描边 + 放大镜 + 镜片内网络节点
与扫描波纹；小尺寸自动简化以保证清晰度。

输出：
  - app.ico                                    Windows 多尺寸图标
  - icon_preview.png                           512px 预览
  - linux_icons/netdiag-{48,64,128,256}.png    Linux hicolor 图标
  - android/app/src/main/res/...               Android 各密度 + 自适应图标
仅依赖 Pillow。
"""

from pathlib import Path
import math
from PIL import Image, ImageDraw, ImageFilter

BASE = Path(__file__).resolve().parent
RES = BASE / "android" / "app" / "src" / "main" / "res"


def lerp(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def rounded_mask(size, radius, supersample=2):
    big = size * supersample
    m = Image.new("L", (big, big), 0)
    ImageDraw.Draw(m).rounded_rectangle(
        [0, 0, big - 1, big - 1], radius=int(radius * supersample), fill=255
    )
    return m.resize((size, size), Image.LANCZOS)


def background(size, simple=False):
    """圆角方形渐变背景，带顶部柔光、底部暗角与内描边。"""
    top = (12, 148, 246)
    mid = (0, 116, 224)
    bot = (0, 74, 160)
    grad = Image.new("RGBA", (size, size))
    gd = ImageDraw.Draw(grad)
    span = max(1, size - 1)
    for y in range(size):
        ty = y / span
        c = lerp(top, mid, ty / 0.55) if ty < 0.55 else lerp(mid, bot, (ty - 0.55) / 0.45)
        gd.line([(0, y), (size - 1, y)], fill=c + (255,))

    if not simple:
        glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse(
            [-int(size * 0.28), -int(size * 0.38), int(size * 0.72), int(size * 0.72)],
            fill=(190, 232, 255, 62),
        )
        glow = glow.filter(ImageFilter.GaussianBlur(size * 0.055))
        grad = Image.alpha_composite(grad, glow)
        shade = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shade)
        for y in range(int(size * 0.62), size):
            t = (y - size * 0.62) / (size * 0.38)
            sd.line([(0, y), (size - 1, y)], fill=(0, 30, 90, int(48 * t)))
        grad = Image.alpha_composite(grad, shade)

    radius = int(size * 0.225)
    mask = rounded_mask(size, radius)
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bg.paste(grad, (0, 0), mask)

    if not simple and size >= 96:
        border = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(border).rounded_rectangle(
            [2, 2, size - 3, size - 3],
            radius=max(1, radius - 2),
            outline=(255, 255, 255, 72),
            width=max(2, int(size * 0.006)),
        )
        border.putalpha(Image.composite(border.getchannel("A"), Image.new("L", (size, size), 0), mask))
        bg = Image.alpha_composite(bg, border)
    return bg


def draw_foreground(canvas, simple=False):
    """在给定画布上绘制放大镜 + 网络节点，坐标以画布尺寸比例计算。"""
    size = canvas.width
    img = canvas.convert("RGBA")
    white = (255, 255, 255, 255)

    def blend(draw_fn):
        """半透明元素在独立图层绘制后合成，避免覆盖底层像素。"""
        nonlocal img
        layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw_fn(ImageDraw.Draw(layer))
        img = Image.alpha_composite(img, layer)

    d = ImageDraw.Draw(img)
    cx, cy = size * 0.445, size * 0.415
    r = size * 0.205
    ring_w = max(2, int(size * (0.042 if simple else 0.036)))

    a = math.radians(45)
    hx0 = cx + r * math.cos(a) - size * 0.008
    hy0 = cy + r * math.sin(a) - size * 0.008
    hx1 = cx + size * 0.245
    hy1 = cy + size * 0.245
    hw = int(size * 0.062)

    if not simple and size >= 128:
        off = max(1, int(size * 0.008))
        def shadow_handle(sd):
            sd.line([(hx0 + off, hy0 + off), (hx1 + off, hy1 + off)],
                    fill=(0, 40, 100, 70), width=hw)
            sd.ellipse([hx1 + off - hw / 2, hy1 + off - hw / 2,
                        hx1 + off + hw / 2, hy1 + off + hw / 2], fill=(0, 40, 100, 70))
        blend(shadow_handle)
        def glass(sd):
            sd.ellipse([cx - r + ring_w, cy - r + ring_w, cx + r - ring_w, cy + r - ring_w],
                       fill=(255, 255, 255, 52))
        blend(glass)
        off2 = max(1, int(size * 0.006))
        def shadow_ring(sd):
            sd.ellipse([cx - r + off2, cy - r + off2, cx + r + off2, cy + r + off2],
                       outline=(0, 45, 110, 65), width=ring_w)
        blend(shadow_ring)

    d = ImageDraw.Draw(img)
    cap = hw / 2
    d.line([(hx0, hy0), (hx1, hy1)], fill=white, width=hw)
    for px, py in ((hx0, hy0), (hx1, hy1)):
        d.ellipse([px - cap, py - cap, px + cap, py + cap], fill=white)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=white, width=ring_w)
    d = ImageDraw.Draw(img)

    if not simple and size >= 192:
        wr = r + size * 0.055
        def waves(sd):
            for i, alpha in enumerate((150, 90)):
                rr = wr + i * size * 0.045
                sd.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=188, end=262,
                       fill=(255, 255, 255, alpha), width=max(2, int(size * 0.010)))
        blend(waves)

    node_r = size * (0.039 if simple else 0.032)
    nodes = [
        (cx - size * 0.075, cy - size * 0.058),
        (cx + size * 0.078, cy - size * 0.028),
        (cx + size * 0.004, cy + size * 0.082),
    ]
    line_w = max(2, int(size * (0.020 if simple else 0.014)))
    if not simple and size >= 128:
        def halos(sd):
            hr = node_r * 1.9
            for nx, ny in nodes:
                sd.ellipse([nx - hr, ny - hr, nx + hr, ny + hr], fill=(255, 255, 255, 62))
        blend(halos)
    def links(sd):
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                sd.line([nodes[i], nodes[j]], fill=(255, 255, 255, 235), width=line_w)
    blend(links)
    d = ImageDraw.Draw(img)
    for nx, ny in nodes:
        d.ellipse([nx - node_r, ny - node_r, nx + node_r, ny + node_r], fill=white)
    return img


def render(size, simple=False):
    return draw_foreground(background(size, simple=simple), simple=simple)


def render_adaptive_foreground(size=512):
    """Android 自适应图标前景：透明背景，主体居中且位于安全区内。"""
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    inner = render(int(size * 0.62), simple=False)
    canvas.alpha_composite(inner, ((size - inner.width) // 2, (size - inner.height) // 2))
    return canvas


def save_android_icons():
    densities = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
    for density, px in densities.items():
        folder = RES / f"mipmap-{density}"
        folder.mkdir(parents=True, exist_ok=True)
        render(px, simple=(px <= 72)).save(folder / "ic_launcher.png", "PNG")

    anydpi = RES / "mipmap-anydpi-v26"
    anydpi.mkdir(parents=True, exist_ok=True)
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <background android:drawable="@color/ic_launcher_background"/>\n'
        '    <foreground android:drawable="@drawable/ic_launcher_foreground"/>\n'
        '</adaptive-icon>\n'
    )
    (anydpi / "ic_launcher.xml").write_text(xml, encoding="utf-8")
    (anydpi / "ic_launcher_round.xml").write_text(xml, encoding="utf-8")

    drawable = RES / "drawable"
    drawable.mkdir(parents=True, exist_ok=True)
    render_adaptive_foreground(512).save(drawable / "ic_launcher_foreground.png", "PNG")

    values = RES / "values"
    values.mkdir(parents=True, exist_ok=True)
    (values / "ic_launcher_background.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <color name="ic_launcher_background">#0078D4</color>\n'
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
