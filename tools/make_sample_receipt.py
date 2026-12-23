#!/usr/bin/env python3
"""Draw samples/receipt-dinner.png: a made-up itemized restaurant receipt with one smudged line. Needs Pillow."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONOB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
LINES = [("c", "HARBOR NOODLE HOUSE", True), ("c", "(made-up sample receipt)", False), ("c", "Table 12   Guests 4", False),
         ("-", "", False),
         ("i", ("Pork dumplings", "14.50"), False), ("i", ("Spicy dan dan noodles", "16.00"), False),
         ("i", ("Garlic noodles", "15.50"), False), ("i", ("Tofu rice bowl", "13.75"), False),
         ("i", ("Duck bun x2", "18.00"), False), ("i", ("Lychee soda x3", "12.00"), False),
         ("i", ("Draft beer x2", "16.00"), False),
         ("-", "", False),
         ("i", ("Subtotal", "105.75"), False), ("i", ("Tax", "9.25"), False), ("i", ("TOTAL", "115.00"), True),
         ("-", "", False), ("c", "Tip not included. Thank you!", False)]


def main():
    W, lh = 520, 34
    H = 70 + lh * len(LINES) + 40
    im = Image.new("RGB", (W, H), (252, 250, 244))
    d = ImageDraw.Draw(im)
    f, fb = ImageFont.truetype(MONO, 20), ImageFont.truetype(MONOB, 21)
    y = 40
    smudge_y = None
    for kind, val, bold in LINES:
        font = fb if bold else f
        if kind == "c":
            w = d.textlength(val, font=font)
            d.text(((W - w) / 2, y), val, font=font, fill=(40, 40, 40))
        elif kind == "-":
            d.text((30, y), "-" * 38, font=f, fill=(120, 120, 120))
        else:
            name, price = val
            d.text((34, y), name, font=font, fill=(30, 30, 30))
            pw = d.textlength(price, font=font)
            d.text((W - 34 - pw, y), price, font=font, fill=(30, 30, 30))
            if name.startswith("Draft beer"):
                smudge_y = y
        y += lh
    # a coffee-ring smudge over the beer line's price, like a wet glass sat on it
    box = (W - 190, smudge_y - 8, W - 20, smudge_y + 34)
    patch = im.crop(box).filter(ImageFilter.GaussianBlur(6))
    im.paste(patch, box[:2])
    d.ellipse([W - 175, smudge_y - 14, W - 40, smudge_y + 40], outline=(196, 170, 130), width=4)
    d.text((W - 200, H - 26), "sample (made-up data)", font=ImageFont.truetype(SANS, 13), fill=(150, 150, 150))
    out = ROOT / "samples" / "receipt-dinner.png"
    im.save(out)
    print(f"drew {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
