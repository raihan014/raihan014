#!/usr/bin/env python3
"""
Build assets/gallery.svg, an auto-playing photo slideshow (slow zoom + cross-fade) for your GitHub README.

HOW TO USE
  1. Put your photos (jpg / jpeg / png / webp) in the  photos/  folder.
  2. Run:  python scripts/make_gallery.py
  3. Commit & push assets/gallery.svg. The README already points to it.

Photos are shown in filename order. Name them like  01_sunset_ride.jpg  and the
part after the number becomes the caption ("SUNSET RIDE").

If the animation ever looks jerky on your PC, try these, one at a time:
  1. ZOOM = 1.0        (turns the slow zoom off, keeps the same fade)
  2. BITMAP_W = 640    (smaller photos = lighter frames)

Needs:  pip install Pillow
"""
import base64, io, re, sys
from pathlib import Path
from PIL import Image, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent.parent
PHOTOS = ROOT / "photos"
OUT = ROOT / "assets" / "gallery.svg"

W, H = 1000, 625          # slide size in the SVG (16:10)
HOLD = 5.0                # seconds each photo stays on screen
FADE = 1.4                # cross-fade seconds
ZOOM = 1.07               # slow zoom at the end of each photo (1.0 = no zoom)
BITMAP_W = 800            # stored photo width in pixels (enough for a 540px wide README image)
MAX_BYTES = 3_000_000     # keep the SVG small so GitHub loads it fast
EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def caption_from(path: Path) -> str:
    stem = re.sub(r"^\d+[\s_\-\.]*", "", path.stem)           # drop leading "01_"
    if not stem or re.match(r"^(img|dsc|pxl|mvimg|photo|image|screenshot)", stem, re.I):
        return ""
    return re.sub(r"[_\-]+", " ", stem).strip().upper()[:48]


def render_slide(path: Path, quality: int, width: int) -> str:
    h = int(width * H / W)
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    # blurred fill background (so portrait / odd-sized photos still look good)
    bg = ImageOps.fit(img, (width, h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(width * 0.028))
    bg = Image.eval(bg, lambda v: int(v * 0.55))
    fg = ImageOps.contain(img, (width, h), Image.LANCZOS)
    bg.paste(fg, ((width - fg.width) // 2, (h - fg.height) // 2))
    buf = io.BytesIO()
    # baseline (not progressive) JPEG: the browser decodes it faster on every frame
    bg.save(buf, "JPEG", quality=quality, optimize=True, progressive=False)
    return base64.b64encode(buf.getvalue()).decode()


def build(files, quality, width):
    n = len(files)
    D = n * HOLD
    f_in = FADE / D * 100
    t_hold = HOLD / D * 100
    t_out = (HOLD + FADE) / D * 100
    zoom = ZOOM > 1.0
    z0 = "transform:scale(1)" if zoom else ""
    z1 = f"transform:scale({ZOOM:g})" if zoom else ""

    css = f"""
    .s{{opacity:0;animation-duration:{D:g}s;animation-iteration-count:infinite;animation-fill-mode:both;animation-timing-function:ease-in-out}}
    .z{{animation-name:fz;transform-origin:{W/2:g}px {H/2:g}px}}
    .f{{animation-name:ff}}
    @keyframes fz{{0%{{opacity:0;{z0}}}{f_in:.3f}%{{opacity:1}}{t_hold:.3f}%{{opacity:1}}{t_out:.3f}%{{opacity:0;{z1}}}100%{{opacity:0;{z1}}}}}
    @keyframes ff{{0%{{opacity:0}}{f_in:.3f}%{{opacity:1}}{t_hold:.3f}%{{opacity:1}}{t_out:.3f}%{{opacity:0}}100%{{opacity:0}}}}
    @keyframes bl{{50%{{opacity:.2}}}}
    .rec{{animation:bl 1.4s steps(1) infinite}}
    .m{{font-family:'Courier New',Consolas,Menlo,monospace}}
    """

    parts = []
    for i, p in enumerate(files):
        b64 = render_slide(p, quality, width)
        if n == 1:
            parts.append(f'<g><image href="data:image/jpeg;base64,{b64}" x="0" y="0" width="{W}" height="{H}" preserveAspectRatio="xMidYMid slice"/></g>')
        else:
            parts.append(f'<g class="s z" style="animation-delay:{i * HOLD:g}s"><image href="data:image/jpeg;base64,{b64}" x="0" y="0" width="{W}" height="{H}" preserveAspectRatio="xMidYMid slice"/></g>')

    overlay = [
        f'<rect x="0" y="{H-150}" width="{W}" height="150" fill="url(#shade)"/>',
        f'<rect x="0" y="0" width="{W}" height="90" fill="url(#shadeTop)"/>',
        '<g stroke="#FF4655" stroke-width="4" fill="none" stroke-linecap="square">'
        f'<path d="M22 58V22H58"/><path d="M{W-58} 22H{W-22}V58"/>'
        f'<path d="M22 {H-58}V{H-22}H58"/><path d="M{W-22} {H-58}V{H-22}H{W-58}"/></g>',
        '<g class="m"><circle class="rec" cx="52" cy="48" r="6" fill="#FF4655"/>'
        '<text x="68" y="53" font-size="15" letter-spacing="4" fill="#FFFFFF" fill-opacity=".9">REC</text></g>',
    ]
    for i, p in enumerate(files):
        cap = caption_from(p)
        label = f"PHOTO {i+1:02d} / {n:02d}"
        txt = f'<text x="52" y="{H-62}" font-size="16" letter-spacing="5" fill="#FF4655">{label}</text>'
        if cap:
            cap = cap.replace("&", "&amp;").replace("<", "&lt;")
            txt += f'<text x="52" y="{H-34}" font-size="24" letter-spacing="4" font-weight="700" fill="#FFFFFF">{cap}</text>'
        if n == 1:
            overlay.append(f'<g class="m">{txt}</g>')
        else:
            overlay.append(f'<g class="s f m" style="animation-delay:{i * HOLD:g}s">{txt}</g>')

    # progress segments
    seg_w, gap = 46, 8
    total = n * seg_w + (n - 1) * gap
    x0 = W - 52 - total
    y = H - 40
    segs, lit = [], []
    for i in range(n):
        x = x0 + i * (seg_w + gap)
        segs.append(f'<rect x="{x}" y="{y}" width="{seg_w}" height="5" rx="2" fill="#FFFFFF" fill-opacity=".28"/>')
        if n == 1:
            lit.append(f'<rect x="{x}" y="{y}" width="{seg_w}" height="5" rx="2" fill="#FF4655"/>')
        else:
            lit.append(f'<rect class="s f" style="animation-delay:{i * HOLD:g}s" x="{x}" y="{y}" width="{seg_w}" height="5" rx="2" fill="#FF4655"/>')
    overlay += segs + lit

    # ONE clip around everything (before: every photo had its own clip, which is slower to draw)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Photo gallery slideshow">
<defs>
<clipPath id="c"><rect width="{W}" height="{H}" rx="16"/></clipPath>
<linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".78"/></linearGradient>
<linearGradient id="shadeTop" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#000" stop-opacity=".55"/><stop offset="1" stop-color="#000" stop-opacity="0"/></linearGradient>
</defs>
<style>{css}</style>
<rect width="{W}" height="{H}" rx="16" fill="#0B0F19"/>
<g clip-path="url(#c)">
{chr(10).join(parts)}
{chr(10).join(overlay)}
</g>
<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="15" fill="none" stroke="#FF4655" stroke-opacity=".55" stroke-width="2"/>
</svg>'''
    return svg


def main():
    files = sorted(p for p in PHOTOS.iterdir() if p.suffix.lower() in EXTS) if PHOTOS.exists() else []
    if not files:
        print("No photos found in", PHOTOS)
        print("Add .jpg / .png / .webp files there and run this script again.")
        sys.exit(1)
    quality, width = 82, BITMAP_W
    while True:
        svg = build(files, quality, width)
        size = len(svg.encode())
        if size <= MAX_BYTES or (quality <= 55 and width <= 640):
            break
        quality = max(55, quality - 7)
        if quality <= 62:
            width = max(640, width - 80)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(svg, encoding="utf-8")
    print(f"Built {OUT.relative_to(ROOT)}  |  {len(files)} photo(s)  |  {size/1024:.0f} KB  |  quality {quality}")
    if size > MAX_BYTES:
        print("Warning: gallery is large. Consider fewer photos (8-10 works best).")


if __name__ == "__main__":
    main()