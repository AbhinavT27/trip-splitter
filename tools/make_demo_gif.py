#!/usr/bin/env python3
"""Build assets/demo.gif from the real demo run (samples/tahoe-weekend.txt -> tests/runs/demo.md). Needs Pillow."""
import re
import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H, PAD = 900, 560, 26
BG, INK, HEAD, ACC, MUTED = (246, 249, 252), (28, 34, 44), (24, 86, 132), (196, 104, 32), (112, 120, 130)
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
f, fb, fh, fs, fm = (ImageFont.truetype(SANS, 17), ImageFont.truetype(BOLD, 17), ImageFont.truetype(BOLD, 24),
                     ImageFont.truetype(SANS, 14), ImageFont.truetype(MONO, 15))
PILL = "Trip Splitter  |  receipts in, who-pays-whom out"
FOOT = "Made-up sample data. Real run of the skill."


def clean(s):
    s = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", s)
    s = s.replace("**", "").replace("`", "").replace("→", "->").strip()
    return re.sub(r"^>\s?", "", s)


def base(title):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 46], fill=HEAD)
    d.text((PAD, 12), PILL, font=fb, fill=(255, 255, 255))
    if title:
        d.text((PAD, 60), title, font=fh, fill=HEAD)
    return im, d


def text_frame(title, lines, mono=False, width=80):
    im, d = base(title)
    y = 102
    for color, bold, text in lines:
        for i, part in enumerate(textwrap.wrap(clean(text), width if not mono else 92) or [""]):
            if y > H - 50:
                break
            d.text((PAD, y), part, font=fm if mono else (fb if bold and i == 0 else f), fill=color)
            y += 21 if mono else 23
        y += 3
    d.text((PAD, H - 28), FOOT, font=fs, fill=MUTED)
    return im


def section(run, emoji):
    m = re.search(rf"^#+[^\n]*{emoji}[^\n]*\n(.*?)(?=^#+\s|\Z)", run, re.S | re.M)
    return [l for l in (m.group(1).strip().splitlines() if m else []) if l.strip() and not re.match(r"^\|?-{3}", l)]


def main():
    run = (ROOT / "tests" / "runs" / "demo.md").read_text(encoding="utf-8")
    sample = (ROOT / "samples" / "tahoe-weekend.txt").read_text(encoding="utf-8").strip().splitlines()
    frames, dur = [], []
    first = text_frame("The receipts (one messy weekend)", [(INK, False, l) for l in sample], mono=True)
    ImageDraw.Draw(first).text((PAD, H - 52), "\"split this, who owes who?\"", font=fb, fill=ACC)
    frames.append(first); dur.append(5200)
    pays = section(run, "💸")
    frames.append(text_frame("Who pays whom (fewest payments)", [(ACC if "->" in clean(l) else INK, "->" in clean(l), l)
                                                                for l in pays])); dur.append(5200)
    rows = [" | ".join(c.strip() for c in l.strip().strip("|").split("|")) for l in section(run, "🧾") if l.startswith("|")]
    frames.append(text_frame("The breakdown (to the cent)", [(INK, i == 0, r) for i, r in enumerate(rows)], mono=True))
    dur.append(5000)
    notes = section(run, "📝")
    frames.append(text_frame("Payment notes, ready to paste", [(INK, False, l) for l in notes])); dur.append(4500)
    chat = section(run, "💬")
    frames.append(text_frame("For the group chat", [(INK, False, l) for l in chat])); dur.append(6000)
    out = ROOT / "assets" / "demo.gif"
    out.parent.mkdir(exist_ok=True)
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=dur, loop=0, optimize=True)
    frames[1].save(ROOT / "assets" / "demo-transfers-frame.png")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
