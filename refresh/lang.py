"""Draws the translated tiles in lang/<code>/ from the English ones in hq/.

The English title sits on a flat dark area, so it is painted over and the
translated title is drawn in its place. Needs only Pillow: no TMDB key.
Wording lives in lang/strings.json. Edit it there and push; the tiles redraw.
"""
import json, multiprocessing, os, shutil
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageStat

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
HQ, OUT = REPO / 'hq', REPO / 'lang'
STRINGS = json.loads((OUT / 'strings.json').read_text(encoding='utf-8'))
FONT = str(HERE / 'fonts' / 'texgyreheros-bold.otf')
BG, WHITE = (26, 26, 26), '#f5f5f5'
LILAC, SAND, GREEN = '#c9b4f5', '#d8c39d', '#c8df82'
LEFT, MAXW, H, RIGHT = 205, 1035, 1440, 1244
SIZE = (1280, 720)


def font(size):
    return ImageFont.truetype(FONT, size)


def width(lines, size):
    ft = font(size)
    return max(ft.getlength(l) for l in lines)


def splits(words, n):
    if n == 1:
        yield [' '.join(words)]
        return
    for i in range(1, len(words) - n + 2):
        for rest in splits(words[i:], n - 1):
            yield [' '.join(words[:i])] + rest


def fit(text, top=190, least=1):
    """Fewest lines that keep the type large; long titles may use up to four."""
    words, best = text.split(), None
    for n in range(min(least, len(words)), min(4, len(words)) + 1):
        for lines in splits(words, n):
            size = min(top, int(top * MAXW / width(lines, top)))
            # A line ending in a short joining word reads badly.
            loose = sum(len(l.split()[-1]) <= 2 and len(l.split()) > 1 for l in lines[:-1])
            loose += 5 * sum(len(l) <= 3 for l in lines) if len(words) > 2 else 0
            score = size - 16 * (n - 1) - 6 * loose - (max(width([l], 100) for l in lines) - min(width([l], 100) for l in lines)) / 100
            if best is None or score > best[0]:
                best = (score, lines, size)
    return best[1], best[2]


def clear(tile):
    """Paint out the English title. Returns None if the tile is not the expected layout."""
    if tile.size != (2560, 1440):
        return None
    if any(abs(a - b) > 4 for a, b in zip(ImageStat.Stat(tile.crop((20, 100, 180, 1340))).mean, BG)):
        return None
    box = tile.crop((190, 0, 1150, H)).convert('L').point(lambda v: 255 if v > 90 else 0).getbbox()
    if not box:
        return None
    top, bottom = max(0, box[1] - 24), min(H - 1, box[3] + 24)
    tile.paste(BG, (150, top, 1150, bottom))
    # Scenes fade in from x=1150, so blend that strip between the rows above and below the title.
    strip = Image.new('RGB', (RIGHT - 1150, 2))
    strip.paste(tile.crop((1150, top - 1, RIGHT, top)), (0, 0))
    strip.paste(tile.crop((1150, bottom, RIGHT, bottom + 1)), (0, 1))
    h = bottom - top
    tile.paste(strip.transform((RIGHT - 1150, h), Image.Transform.AFFINE, (1, 0, 0, 0, 1 / h, .5), Image.Resampling.BILINEAR), (1150, top))
    return tile


def draw(tile, group, entry):
    d = ImageDraw.Draw(tile)
    if group == 'By Decade':
        text = entry[0]
        size = min(310, int(310 * 1080 / width([text], 310)))
        ft = font(size)
        box = d.textbbox((0, 0), '0', font=ft)
        x, y = LEFT, (H - (box[3] - box[1])) / 2 - box[1]
        digits = [i for i, c in enumerate(text) if c.isdigit()]
        for part, colour in ((text[:digits[0]], GREEN), (text[digits[0]:digits[-1] + 1], WHITE), (text[digits[-1] + 1:], GREEN)):
            d.text((x, y), part, font=ft, fill=colour)
            x += ft.getlength(part)
        return
    if len(entry) == 3:
        (a, sa), (b, sb) = fit(entry[1]), fit(entry[2])
        lines, size, coloured = a + b, min(sa, sb), len(b)
    else:
        lines, size = fit(entry[0], least=2 if group == 'Discover' else 1)
        coloured = 1 if group == 'Discover' and len(lines) > 1 else 0
    accent = SAND if group == 'Film Collections' else LILAC
    if group == 'International Cinema':
        accent = WHITE
    step = round(size * 1.12)
    y = (H - step * len(lines)) // 2 - 15
    for i, line in enumerate(lines):
        d.text((LEFT, y + i * step), line, font=font(size), fill=accent if i >= len(lines) - coloured else WHITE)


def one(key):
    src = HQ / (key + '.jpg')
    if not src.exists():
        return key, False
    with Image.open(src) as im:
        base = clear(im.convert('RGB'))
    if base is None:
        print('SKIP (layout)', key, flush=True)
        return key, False
    info = STRINGS['tiles'][key]
    for code in STRINGS['languages']:
        tile = base.copy()
        draw(tile, info['group'], info[code])
        tile.resize(SIZE, Image.Resampling.LANCZOS).save(OUT / code / (key + '.jpg'), 'JPEG', quality=82, optimize=True)
    return key, True


def main():
    for code in STRINGS['languages']:
        shutil.rmtree(OUT / code, ignore_errors=True)
        (OUT / code).mkdir(parents=True)
    with multiprocessing.Pool(os.cpu_count() or 2) as pool:
        done = sorted(k for k, ok in pool.map(one, STRINGS['tiles'], chunksize=4) if ok)
    (OUT / 'index.json').write_text(json.dumps({'keys': done}, separators=(',', ':')))
    print(f'{len(done)} of {len(STRINGS["tiles"])} tiles drawn in {len(STRINGS["languages"])} languages.')


if __name__ == '__main__':
    main()
