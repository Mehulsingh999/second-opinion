"""Turns the 40 text invoices into images a store would really get, in 3 quality levels:
  scan   clean, straight, sharp
  phone  slight tilt, uneven light, a little blur, JPEG
  rough  tilted, shadow across the page, blurry, noisy, a coffee ring, low-quality JPEG
Writes data/photos/V01.jpg ... and adds "quality" to data/invoices.json. Seeded.
Run: python scripts/make_photos.py   (needs Pillow; the zip already includes the photos)
"""
import json
import pathlib
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[1]
R = random.Random(10)
FONT_PATHS = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "C:/Windows/Fonts/consola.ttf",
              "/System/Library/Fonts/Menlo.ttc"]


def font(size):
    for p in FONT_PATHS:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    return ImageFont.load_default()


def render(text):
    f = font(26)
    lines = text.split("\n")
    w = max(int(f.getlength(l)) for l in lines) + 120
    h = len(lines) * 36 + 120
    img = Image.new("RGB", (w, h), (250, 248, 242))
    d = ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        d.text((60, 60 + i * 36), l, fill=(30, 30, 32), font=f)
    return img


def degrade(img, level):
    if level == "scan":
        return img.convert("L").convert("RGB"), 92
    w, h = img.size
    # uneven lighting / shadow
    shade = Image.new("L", (w, h), 0)
    sd = ImageDraw.Draw(shade)
    strength = 70 if level == "phone" else 150
    x0 = R.randint(0, w // 2)
    for i in range(w):
        v = max(0, int(strength * (1 - abs(i - x0) / (w * 0.9))))
        sd.line([(i, 0), (i, h)], fill=v)
    dark = Image.new("RGB", (w, h), (40, 35, 30))
    img = Image.composite(dark, img, shade.filter(ImageFilter.GaussianBlur(40)))
    d = ImageDraw.Draw(img)
    if level == "rough":
        # a smudge across part of the page, like a thumb or a wet spot
        sx, sy = R.randint(w // 4, w - 200), R.randint(h // 4, h - 60)
        sm = Image.new("L", (w, h), 0)
        ImageDraw.Draw(sm).ellipse([sx, sy, sx + R.randint(140, 220), sy + R.randint(30, 50)], fill=170)
        img = Image.composite(Image.new("RGB", (w, h), (205, 195, 180)), img, sm.filter(ImageFilter.GaussianBlur(9)))
        d = ImageDraw.Draw(img)
        # a fold line
        fy = R.randint(h // 3, 2 * h // 3)
        d.line([(0, fy), (w, fy + R.randint(-20, 20))], fill=(120, 115, 108), width=3)
        cx, cy, r = R.randint(w // 3, w - 80), R.randint(h // 3, h - 80), R.randint(55, 85)
        for k in range(6):
            d.ellipse([cx - r - k, cy - r - k, cx + r + k, cy + r + k], outline=(150, 110, 70))
        px = img.load()
        for _ in range(w * h // 18):
            x, y = R.randrange(w), R.randrange(h)
            c = R.randint(-45, 45)
            p = px[x, y]
            px[x, y] = tuple(max(0, min(255, v + c)) for v in p)
    angle = R.uniform(-2.5, 2.5) if level == "phone" else R.uniform(-6, 6)
    img = img.rotate(angle, expand=True, fillcolor=(90, 84, 76), resample=Image.BICUBIC)
    img = img.filter(ImageFilter.GaussianBlur(0.9 if level == "phone" else 2.1))
    scale = 0.75 if level == "phone" else 0.5
    img = img.resize((int(img.width * scale), int(img.height * scale)), Image.BILINEAR)
    return img, (60 if level == "phone" else 30)


def main():
    p = ROOT / "data" / "invoices.json"
    inv = json.loads(p.read_text(encoding="utf-8"))
    levels = ["scan"] * 10 + ["phone"] * 15 + ["rough"] * 15
    R.shuffle(levels)
    for v, level in zip(inv, levels):
        img, q = degrade(render(v["text"]), level)
        img.save(ROOT / "data" / "photos" / f"{v['id']}.jpg", quality=q)
        v["quality"] = level
        v["photo"] = f"data/photos/{v['id']}.jpg"
    p.write_text(json.dumps(inv, indent=2), encoding="utf-8")
    print("photos:", {l: levels.count(l) for l in set(levels)})


if __name__ == "__main__":
    main()
