"""Daily artwork refresh for the shelves in shelves.json.

Re-renders every tile and background in hq/ from live TMDB data, using the
Shipflix renderer (MIT, vendored in refresh/app) with sharper sources:
780px posters, original-size backdrops and higher WebP quality.

Needs the TMDB_API_KEY environment variable (a TMDB v3 API key).
If a folder fails to render, its previous images in hq/ are kept.
"""
import os, sys, json, shutil, threading, urllib.parse, multiprocessing, concurrent.futures as cf
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT = REPO / 'hq'
os.environ.setdefault('ARTWORK_STATE', str(REPO / '.refresh-state'))
sys.path.insert(0, str(HERE))

from PIL import Image, ImageFont, ImageDraw
from app import render as base

FONT = str(HERE / 'fonts' / 'texgyreheros-bold.otf')
base.font = lambda size, bold=True, path=None, index=None: ImageFont.truetype(FONT, int(size))

from app import artwork as art, build, client as clientmod
from app.client import Client, SourceUnavailable

KEY = os.environ.get('TMDB_API_KEY', '').strip()
if not KEY:
    sys.exit('TMDB_API_KEY is not set')


class KeyClient(Client):
    """Shipflix client using a v3 API key, sharper posters and full-size backdrops."""

    def api(self, endpoint, params=None, refresh=False):
        params = {k: v for k, v in (params or {}).items() if v is not None and v != ''}
        query = urllib.parse.urlencode(params)
        cache = self.cache / 'api' / (base.digest(str(self.today) + '|' + endpoint + '?' + query) + '.json')
        if cache.exists() and not refresh:
            return json.loads(cache.read_text())
        url = 'https://api.themoviedb.org/3/' + endpoint + '?' + urllib.parse.urlencode({**params, 'api_key': KEY})
        return json.loads(self.download(url, None if refresh else cache))

    def download(self, url, path=None, headers=None):
        # Same as Shipflix's, but temp files carry the process id, since rendering runs in parallel processes.
        import time, urllib.request, urllib.error
        if path and path.exists():
            return path.read_bytes()
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'StrandArtwork/1.0', **(headers or {})})
                with urllib.request.urlopen(req, timeout=35) as res:
                    data = res.read()
                if path:
                    tmp = path.with_name(f'{path.name}.{os.getpid()}.{threading.get_ident()}.tmp')
                    tmp.write_bytes(data)
                    tmp.replace(path)
                return data
            except Exception as exc:
                if isinstance(exc, urllib.error.HTTPError) and exc.code in (400, 401, 403, 404):
                    raise SourceUnavailable('Remote source refused the lookup') from exc
                if attempt == 3:
                    raise SourceUnavailable('Remote artwork source unavailable') from exc
                time.sleep(min(8, 2 ** attempt))

    def image(self, path, size='w500'):
        if size == 'w500':
            size = 'w780'
        if path.startswith('https://image.tmdb.org/t/p/w1280/'):
            path = path.replace('/w1280/', '/original/')
        return super().image(path, size)


client = KeyClient()
art.poster_image = lambda t: client.image(t['poster_path'])
# Render losslessly to the stage folder; final images are written as JPEG,
# which Strand scales down far more smoothly than WebP.
art.write_tile = lambda tile, path: tile.convert('RGB').save(path, 'WEBP', lossless=True)
_save = Image.Image.save
def _lossless_save(self, fp, format=None, **params):
    if str(fp).endswith('.webp') and '.refresh-stage' in str(fp):
        params = {'lossless': True}
        format = 'WEBP'
    return _save(self, fp, format, **params)
Image.Image.save = _lossless_save
CUSTOM = json.loads((HERE / 'custom-tiles.json').read_text())


def custom_title(tile, lines):
    d = ImageDraw.Draw(tile)
    size = 190
    while max(base.font(size).getlength(l) for l in lines) > 1035:
        size -= 2
    ft = base.font(size)
    lh = round(size * 1.12)
    y = (1440 - lh * len(lines)) // 2 - 15
    for i, l in enumerate(lines):
        d.text((205, y + i * lh), l, font=ft, fill='#c9b4f5' if i == len(lines) - 1 else '#f5f5f5')


def load_curated():
    cur = json.loads((HERE / 'data' / 'curated.json').read_text())
    for group in ('moods', 'basedOn', 'characters', 'logos'):
        for entry in cur[group].values():
            entry['file'] = str(HERE / entry['file'])
    # Based-on scenes: full-size TMDB stills instead of the bundled 1280px copies.
    for entry in cur['basedOn'].values():
        url = entry.get('url', '')
        if url.startswith('https://image.tmdb.org/t/p/w1280/'):
            try:
                client.image(url)
                entry['file'] = str(client.cache / 'images' / base.digest(url.replace('/w1280/', '/original/')))
            except SourceUnavailable:
                pass
    rotation = json.loads((HERE / 'data' / 'anime-rotation.json').read_text())
    if rotation:
        from app.anime import weekly_characters
        cur = weekly_characters(cur, rotation)
    return cur


JOBS = None
ORIGINAL_DRAW = art.draw_title


def service_tile(spec, out):
    if spec.get('asset'):
        Image.open(HERE / spec['asset']).convert('RGB').save(out, 'WEBP', lossless=True)
        return
    logo = HERE / spec['logo'] if spec.get('logo') else None
    if logo and logo.exists():
        # Owner-supplied official logo file, centred on a dark tile like Shipflix's streaming tiles.
        tile = Image.new('RGB', (2560, 1440), (20, 20, 22))
        mark = Image.open(logo).convert('RGBA')
        scale = min(1500 / mark.width, 560 / mark.height)
        mark = mark.resize((round(mark.width * scale), round(mark.height * scale)), Image.Resampling.LANCZOS)
        tile.paste(mark, ((2560 - mark.width) // 2, (1440 - mark.height) // 2), mark)
        tile.save(out, 'WEBP', lossless=True)
        return
    # Plain name tile in the Shipflix streaming-tile layout (no logo artwork).
    from PIL import ImageFilter
    tile = Image.new('RGB', (2560, 1440), (20, 20, 22))
    glow = Image.new('L', (2560, 1440), 0)
    ImageDraw.Draw(glow).ellipse((380, -500, 2180, 1300), fill=70)
    glow = glow.filter(ImageFilter.GaussianBlur(260))
    tile = Image.composite(Image.new('RGB', tile.size, (48, 44, 62)), tile, glow)
    d = ImageDraw.Draw(tile)
    size = 300
    while base.font(size).getlength(spec['text']) > 1900:
        size -= 6
    ft = base.font(size)
    w = ft.getlength(spec['text'])
    box = ft.getbbox(spec['text'])
    d.text(((2560 - w) / 2, (1440 - (box[3] + box[1])) / 2), spec['text'], font=ft, fill='#f5f5f5')
    tile.save(out, 'WEBP', lossless=True)


def render_one(i):
    prepared, chosen, curated, stage, previous = JOBS
    r = prepared[i]
    spec = CUSTOM.get(r['key'], {}).get('tile')
    if spec:
        try:
            images = stage / 'images'
            images.mkdir(parents=True, exist_ok=True)
            service_tile(spec, images / (r['key'] + '.webp'))
            build.render_background(r, client, images / (r['key'] + '-background.webp'))
            print('Rendered', r.get('category'), '/', r['title'], flush=True)
            return True
        except Exception as exc:
            print('KEEP OLD', r['key'], type(exc).__name__, flush=True)
            return False
    if r['key'] in CUSTOM:
        art.draw_title = lambda tile, g, t, L=CUSTOM[r['key']]['lines']: custom_title(tile, L)
    else:
        art.draw_title = ORIGINAL_DRAW
    try:
        build.render_record(r, client, chosen, curated, stage, previous)
        return True
    except Exception as exc:
        print('KEEP OLD', r['key'], type(exc).__name__, flush=True)
        return False


def slug_of(folder):
    return folder.get('coverImageURL', '').rsplit('/', 1)[-1].rsplit('.', 1)[0]


def top_three(recipe):
    """Covers for a tile that follows a ranked list: its first three titles, number one in front."""
    if 'tmdbList' not in recipe['sources'][0]:
        return []
    try:
        titles = client.source(recipe['sources'][0])
    except SourceUnavailable:
        return []
    return titles[:3] if len(titles) >= 3 else []


def main():
    # The vendored code resolves bundled files relative to its own folder.
    build.ROOT = HERE
    art.ROOT = HERE
    os.chdir(HERE)
    # shelves.json is the public setup; refresh/extra-shelves.json holds extra folders
    # that are rendered but not offered on the website (the owner's personal shelves).
    shelves = []
    for name in ('shelves.json', 'refresh/extra-shelves.json'):
        if (REPO / name).exists():
            shelves += json.loads((REPO / name).read_text())
    catalog = {r['id']: r for r in json.loads((HERE / 'data' / 'catalog.json').read_text())['folders']}
    seed = json.loads((HERE / 'data' / 'seed.json').read_text())
    curated = load_curated()

    # Every Shipflix folder that has its own generated artwork, so anyone's
    # setup can be upgraded. Franchise folders keep Shipflix's own artwork.
    RENDERED = {'stack', 'logo', 'scene', 'person'}
    recipes, seen = [], set()
    for r in catalog.values():
        if r['style'] in RENDERED:
            recipes.append(dict(r))
            seen.add(r['key'])
    # Custom folders that only exist in this repo's shelves.json (the IMDb shelves).
    for shelf in shelves:
        for f in shelf.get('source', {}).get('group', {}).get('_0', {}).get('contentSources', []):
            slug = slug_of(f)
            if '/hq/' not in f.get('coverImageURL', '') or f['id'] in catalog or slug in seen:
                continue
            recipes.append({'id': f['id'], 'key': slug, 'category': shelf['title'], 'title': f['title'],
                            'style': 'stack', 'sources': f['sources'], 'recommended': 'False'})
            seen.add(slug)
    all_recipes = list(recipes)
    only = [x.strip() for x in os.environ.get('REFRESH_ONLY', '').split(',') if x.strip()]
    if only:
        # Manual runs can redraw just some folders: keys or key prefixes, e.g. "norwegian-streaming".
        recipes = [r for r in recipes if any(r['key'].startswith(o) for o in only)]
    print(f'{len(recipes)} folders to render' + (f' (only: {", ".join(only)})' if only else ''), flush=True)

    prepared = []
    with cf.ThreadPoolExecutor(6) as pool:
        futures = {pool.submit(build.prepare, r, client, seed.get(r['key']), None): r for r in recipes}
        for fut in cf.as_completed(futures):
            r = futures[fut]
            try:
                prepared.append(fut.result())
            except Exception as exc:
                print('SKIP (source)', r['key'], type(exc).__name__, flush=True)

    standard = [r for r in prepared if r['key'] not in CUSTOM]
    custom = [r for r in prepared if r['key'] in CUSTOM]
    chosen = build.assign_stacks(standard)
    for r in custom:
        pinned = top_three(r) or [{'poster_path': p} for p in CUSTOM[r['key']]['stack']]
        extra = [t for t in r['titles'] if t['poster_path'] not in {p['poster_path'] for p in pinned}]
        chosen[r['key']] = (pinned + extra)[:3]
        r['style'] = 'stack'

    stage = REPO / '.refresh-stage'
    previous = REPO / '.refresh-previous'
    shutil.rmtree(stage, ignore_errors=True)
    shutil.rmtree(previous, ignore_errors=True)
    previous.mkdir(parents=True)
    stage.mkdir(parents=True)
    if OUT.exists():
        (previous / 'images').symlink_to(OUT.resolve())

    global JOBS
    JOBS = (prepared, chosen, curated, stage, previous)
    workers = max(1, (os.cpu_count() or 2))
    print(f'Rendering {len(prepared)} folders with {workers} processes', flush=True)
    with multiprocessing.get_context('fork').Pool(workers) as pool:
        results = pool.map(render_one, range(len(prepared)), chunksize=4)
    ok = sum(results)
    failed = len(results) - ok

    OUT.mkdir(exist_ok=True)
    for p in (stage / 'images').glob('*.webp'):
        with Image.open(p) as im:
            im.convert('RGB').save(OUT / (p.stem + '.jpg'), 'JPEG', quality=85, optimize=False)
        old = OUT / p.name
        if old.exists():
            old.unlink()
    shutil.rmtree(stage, ignore_errors=True)
    shutil.rmtree(previous, ignore_errors=True)
    # Index of folders with both images, read by the upgrade page.
    keys = sorted(r['key'] for r in all_recipes
                  if (OUT / (r['key'] + '.jpg')).exists() and (OUT / (r['key'] + '-background.jpg')).exists())
    (OUT / 'index.json').write_text(json.dumps({'keys': keys}, separators=(',', ':')))
    print(f'Refreshed {ok} folders, kept previous images for {failed}. {len(keys)} folders available.')


if __name__ == '__main__':
    main()
