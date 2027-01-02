"""Keeps the IMDb genre tiles (Top Crime Movies, Top Comedy Series ...) in IMDb order.

First time, on your own computer:    python3 refresh/imdb-genres.py setup
Your shelves, copied from Strand:    pbpaste | python3 refresh/imdb-genres.py shelves | pbcopy
Every day, in GitHub Actions:        python3 refresh/imdb-genres.py

Strand cannot sort by IMDb rating, so each genre gets a public list on your TMDB
account, filled in ranked order. Titles in IMDb's Top 250 keep their chart position;
the rest follow by IMDb's weighted rating, from IMDb's public data files
(https://developer.imdb.com/non-commercial-datasets/, personal and non-commercial use).
"""
import concurrent.futures as cf, getpass, gzip, json, os, ssl, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request, webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
LISTS, IDS = HERE / 'imdb-lists.json', HERE / 'data' / 'imdb-tmdb-ids.json'
API = os.environ.get('TMDB_API_BASE', 'https://api.themoviedb.org')
DATA = os.environ.get('IMDB_DATA_BASE', 'https://datasets.imdbws.com')
CHART = {'movie': 8647021, 'tv': 8647022}      # TMDB copies of the IMDb Top 250 charts
TYPES = {'movie': {'movie'}, 'tv': {'tvSeries', 'tvMiniSeries'}}
VOTES = {'movie': 25000, 'tv': 10000}          # the minimum number of votes IMDb's charts use
SIZE = 100
PATIENCE = float(os.environ.get('TMDB_PATIENCE', 1))
OTHER = {'Animation', 'Documentary'}           # these have tiles of their own
NOISE = {'Talk-Show', 'News', 'Reality-TV', 'Game-Show'}
# key: (tile id, media type, tile name, any of these IMDb genres)
GENRES = {
    'imdb-movies-action': ('4FA5FD68-93E0-5D20-93B1-282CDFA8AE08', 'movie', 'Top Action Movies', {'Action'}),
    'imdb-movies-adventure': ('DC45A82F-D667-5268-AD11-EC5E620296E5', 'movie', 'Top Adventure Movies', {'Adventure'}),
    'imdb-movies-animation': ('599B66D3-DCFB-5647-B609-AA33E81CDD49', 'movie', 'Top Animated Movies', {'Animation'}),
    'imdb-movies-comedy': ('62E59499-C666-5B00-80B5-F42C1A9E45E9', 'movie', 'Top Comedy Movies', {'Comedy'}),
    'imdb-movies-crime': ('45368136-7FF0-5B65-9264-B85339F7144A', 'movie', 'Top Crime Movies', {'Crime'}),
    'imdb-movies-drama': ('F10E4731-3225-5156-B4DC-2E428E59B2BF', 'movie', 'Top Drama Movies', {'Drama'}),
    'imdb-movies-scifi': ('64ECCA4F-8C14-5220-829C-E0F5CB4B9D6F', 'movie', 'Top Sci-Fi Movies', {'Sci-Fi'}),
    'imdb-movies-thriller': ('E972E145-A07F-5B20-B85B-F1770C328BCB', 'movie', 'Top Thriller Movies', {'Thriller'}),
    'imdb-movies-war': ('37288F30-BF9F-5519-97E1-5B9A6FDCD99F', 'movie', 'Top War Movies', {'War'}),
    'imdb-movies-western': ('51007163-1A0B-5889-BC2C-7B7521051AC4', 'movie', 'Top Western Movies', {'Western'}),
    'imdb-series-drama': ('911B742B-85CD-5AD4-8216-CC948229D439', 'tv', 'Top Drama Series', {'Drama'}),
    'imdb-series-crime': ('A9497CEC-74DC-5EB3-8398-7E3A94BA9F44', 'tv', 'Top Crime Series', {'Crime'}),
    'imdb-series-comedy': ('BFA67722-0AE4-5357-874A-3CAE7DB62FFB', 'tv', 'Top Comedy Series', {'Comedy'}),
    'imdb-series-animation': ('82B5434E-AAEB-5D64-8BF9-DFE324D34071', 'tv', 'Top Animated Series', {'Animation'}),
    'imdb-series-scifi': ('2893FD7A-651E-5BA5-8BF0-8DAAFD412C1B', 'tv', 'Top Sci-Fi & Fantasy Series', {'Sci-Fi', 'Fantasy'}),
    'imdb-series-mystery': ('61020CF3-80F3-5D36-95B6-9C626BD42611', 'tv', 'Top Mystery Series', {'Mystery'}),
    'imdb-series-action': ('7502EC70-C9CC-5ABD-8A5B-DD0D017E39A0', 'tv', 'Top Action & Adventure Series', {'Action', 'Adventure'}),
    'imdb-series-documentary': ('E00563E4-37E6-5E57-826C-D0BFCD1D5D35', 'tv', 'Top Documentary Series', {'Documentary'}),
}
# Python from python.org on a Mac has no certificates of its own; macOS keeps them here.
TLS = ssl.create_default_context(cafile='/etc/ssl/cert.pem') if sys.platform == 'darwin' and os.path.exists('/etc/ssl/cert.pem') else None


class Tmdb:
    def __init__(self, write, key='', read=''):
        self.write, self.key, self.read = write, key, read

    def call(self, method, path, body=None, params=None, token=None):
        params = dict(params or {})
        headers = {'Accept': 'application/json', 'User-Agent': 'StrandArtwork/1.0'}
        if path.startswith('/3/') and self.key:
            params['api_key'] = self.key
        else:
            headers['Authorization'] = 'Bearer ' + (token or (self.read if path.startswith('/3/') and self.read else self.write))
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json;charset=utf-8'
        url = API + path + ('?' + urllib.parse.urlencode(params) if params else '')
        for attempt in range(6):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, data, headers, method=method), timeout=40, context=TLS) as r:
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code == 404 and method == 'GET':
                    return {}
                if e.code != 429 and e.code < 500 or attempt == 5:
                    # Never print the address: it can hold the API key.
                    raise RuntimeError(f'TMDB answered {e.code} on {path}') from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == 5:
                    raise RuntimeError(f'TMDB could not be reached on {path}: {type(e).__name__}') from None
            time.sleep(2 ** attempt / 2)


def rows(name):
    folder = Path(os.environ.get('IMDB_DATA_DIR') or HERE / '__pycache__')
    folder.mkdir(exist_ok=True)
    path = folder / (name + '.tsv.gz')
    if not path.exists() or time.time() - path.stat().st_mtime > 20 * 3600 and not os.environ.get('IMDB_DATA_DIR'):
        print('Downloading', path.name, flush=True)
        tmp = path.with_suffix('.part')
        with urllib.request.urlopen(f'{DATA}/{path.name}', timeout=120, context=TLS) as r, open(tmp, 'wb') as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp.replace(path)
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        next(f)
        for line in f:
            yield line.rstrip('\n').split('\t')


def imdb_titles():
    votes = {r[0]: (float(r[1]), int(r[2])) for r in rows('title.ratings') if int(r[2]) >= min(VOTES.values())}
    out = {'movie': [], 'tv': []}
    for r in rows('title.basics'):
        if r[0] not in votes:
            continue
        rating, count = votes[r[0]]
        for media, types in TYPES.items():
            if r[1] in types and count >= VOTES[media]:
                m = VOTES[media]
                out[media].append({'imdb': r[0], 'title': r[2], 'genres': set(r[8].split(',')),
                                   'score': count / (count + m) * rating + m / (count + m) * 7.0})
    for media in out:
        out[media].sort(key=lambda t: (-t['score'], t['imdb']))
    return out


def candidates(titles, key):
    _, media, _, wanted = GENRES[key]
    skip = NOISE | (OTHER - wanted)
    return [t for t in titles[media] if t['genres'] & wanted and not t['genres'] & skip]


def chart(api, media):
    """TMDB id -> position in IMDb's own Top 250."""
    order, page = {}, 1
    while page <= 20:
        items = api.call('GET', f'/3/list/{CHART[media]}', params={'page': page}).get('items', [])
        new = [i['id'] for i in items if i.get('media_type', media) == media and i['id'] not in order]
        if not new:
            break
        for i in new:
            order[i] = len(order)
        page += 1
    return order


def live(api, number):
    out, page = [], 1
    while True:
        d = api.call('GET', f'/4/list/{number}', params={'page': page})
        out += [i['id'] for i in d.get('results', [])]
        if page >= d.get('total_pages', 1):
            return out
        page += 1


def matching(now, want):
    """How many places from the top are right."""
    return next((i for i, (a, b) in enumerate(zip(now, want)) if a != b), min(len(now), len(want)))


def settle(api, number, goal):
    """TMDB can take a while to show a change, so look several times. Returns the list as it is then."""
    for wait in (0, 1, 2, 4, 8, 15):
        time.sleep(wait * PATIENCE)
        now = live(api, number)
        if now == goal:
            break
    return now


def write(api, number, media, want, batch=20, rounds=6):
    """Puts a list in order. Returns '' when TMDB shows it that way, else what is wrong.

    TMDB sometimes applies batches late and out of order. So everything from the first wrong
    place is taken out and added again, and each batch must show up before the next is sent."""
    def items(ids):
        return {'items': [{'media_type': media, 'media_id': n} for n in ids]}
    want, left_out = list(want), 0
    now = live(api, number)
    for _ in range(rounds):
        spot = matching(now, want)
        if now[spot:]:
            api.call('DELETE', f'/4/list/{number}/items', items(now[spot:]))
            now = settle(api, number, want[:spot])
            if now != want[:spot]:
                continue
        while len(now) < len(want):
            end = len(now) + batch
            api.call('POST', f'/4/list/{number}/items', items(want[len(now):end]))
            now = settle(api, number, want[:end])
            if now != want[:end]:
                gone = [n for n in want[:end] if n not in set(now)]
                if now == [n for n in want[:end] if n not in gone] and left_out + len(gone) <= 5:
                    # TMDB does not take these titles; the rest is right.
                    left_out += len(gone)
                    want = [n for n in want if n not in gone]
                else:
                    break
        if now == want and (now := live(api, number)) == want:
            if left_out:
                print(f'  TMDB left out {left_out} title(s), the order is right')
            return ''
    return f'STILL DIFFERS: {len(now)} of {len(want)} titles, from place {matching(now, want) + 1}'


def fill(api):
    lists = json.loads(LISTS.read_text())
    ids = json.loads(IDS.read_text()) if IDS.exists() else {}
    titles = imdb_titles()
    # The charts reach below the first 100 of a genre only rarely; 160 leaves room for both.
    picks = {k: candidates(titles, k)[:SIZE + 60] for k in lists if k in GENRES}
    todo = sorted({(t['imdb'], GENRES[k][1]) for k, ts in picks.items() for t in ts if t['imdb'] not in ids})
    if todo:
        print(f'Looking up {len(todo)} titles on TMDB', flush=True)

    def find(job):
        found = api.call('GET', '/3/find/' + job[0], params={'external_source': 'imdb_id'})
        hits = found.get('movie_results' if job[1] == 'movie' else 'tv_results') or []
        return job[0], hits[0]['id'] if hits else None
    with cf.ThreadPoolExecutor(8) as pool:
        for imdb, number in pool.map(find, todo):
            if number:
                ids[imdb] = number
    IDS.write_text(json.dumps(ids, sort_keys=True, separators=(',', ':')))
    ranks = {}
    for media in CHART:
        try:
            ranks[media] = chart(api, media)
        except RuntimeError as e:
            print('Top 250 not available, using the ratings alone:', e)
            ranks[media] = {}
    failed = 0
    for key, ts in picks.items():
        _, media, name, _ = GENRES[key]
        known = [(ids[t['imdb']], t['title']) for t in ts if t['imdb'] in ids]
        if len(known) < 15 or len(known) < .8 * len(ts):
            print(f'KEEP OLD {name}: only {len(known)} of {len(ts)} titles found')
            failed += 1
            continue
        rank = ranks[media]
        order = list(dict.fromkeys(known))
        order = sorted([x for x in order if x[0] in rank], key=lambda x: rank[x[0]]) + [x for x in order if x[0] not in rank]
        want = list(dict.fromkeys(x[0] for x in order))[:SIZE]
        number = lists[key]
        try:
            if live(api, number) == want:
                print(f'{name}: no change')
                continue
            problem = write(api, number, media, want)
        except RuntimeError as e:
            print(f'{name}: {e}')
            failed += 1
            continue
        failed += bool(problem)
        print(f'{name}: {len(want)} titles' + (f' ({problem})' if problem else '') + ', first: ' + ', '.join(x[1] for x in order[:3]), flush=True)
    return failed



def point(shelves):
    """Points the IMDb tiles in a Strand setup at the ranked lists."""
    lists = {tile: (number, media) for tile, number, media in (
        ('F3CB88FA-E810-5E59-975A-E886712FC778', CHART['movie'], 'movie'),
        ('5835B6CE-19E6-58C0-8DFB-E679D949936C', CHART['tv'], 'tv'))}
    for key, number in json.loads(LISTS.read_text()).items():
        lists[GENRES[key][0]] = (number, GENRES[key][1])
    done = 0
    for shelf in shelves:
        for tile in (((shelf.get('source') or {}).get('group') or {}).get('_0') or {}).get('contentSources') or []:
            if tile.get('id') in lists:
                number, media = lists[tile['id']]
                tile['sources'] = [{'tmdbList': {'_0': {'itemCount': 0, 'listId': number, 'listName': tile['title'],
                                                        'mediaType': media, 'sortBy': 'original'}}}]
                done += 1
    return done


def convert(text):
    shelves = json.loads(text)
    if not isinstance(shelves, list):
        raise ValueError
    done = point(shelves)
    return json.dumps(shelves, ensure_ascii=False, separators=(',', ':')), done


def browse(url):
    """Opens Google Chrome on a Mac, or the default browser if Chrome is missing."""
    if sys.platform == 'darwin' and subprocess.run(['open', '-a', 'Google Chrome', url], capture_output=True).returncode == 0:
        return
    webbrowser.open(url)


def setup():
    print('1. Open https://www.themoviedb.org/settings/api and copy "API Read Access Token" (the long one).')
    read = ''.join(getpass.getpass('2. Paste it here and press Enter (nothing is shown): ').split())
    if len(read) < 100:
        sys.exit('That looks too short. Copy the long API Read Access Token, not the short API key.')
    request = Tmdb(read).call('POST', '/4/auth/request_token', {})['request_token']
    url = 'https://www.themoviedb.org/auth/access?request_token=' + request
    print('3. Approve access in the Chrome window that opens. If none opens, use this address:\n   ' + url)
    browse(url)
    input('4. Press Enter here when TMDB says it is approved: ')
    write = Tmdb(read).call('POST', '/4/auth/access_token', {'request_token': request})['access_token']
    api = Tmdb(write, read=read)
    lists = json.loads(LISTS.read_text()) if LISTS.exists() else {}
    for key, (_, media, name, _) in GENRES.items():
        if key in lists:
            continue
        made = api.call('POST', '/4/list', {'name': 'IMDb ' + name, 'iso_639_1': 'en', 'iso_3166_1': 'US', 'public': True,
                                            'description': 'Ranked by IMDb rating. Updated daily.'})
        if not made.get('id'):
            sys.exit('TMDB did not create the list ' + name)
        lists[key] = made['id']
        LISTS.write_text(json.dumps(lists, indent=1) + '\n')
    print(f'{len(lists)} lists ready. Filling them now, this takes a few minutes.')
    failed = fill(api)
    try:
        subprocess.run(['gh', 'secret', 'set', 'TMDB_ACCESS_TOKEN'], input=write.encode(), cwd=REPO, check=True)
        print('Saved the access as a GitHub secret, for the daily update.')
    except (OSError, subprocess.CalledProcessError):
        failed += 1
        print('The lists work, but the GitHub secret could not be saved. Run "gh auth login", then this setup again.')
    path = REPO / 'shelves.json'
    text = path.read_text()
    fixed, done = convert(text)
    path.write_text(fixed + ('\n' if text.endswith('\n') else ''))
    print(f'Updated {done} IMDb tiles in shelves.json.')
    print('All done.' if not failed else f'Finished with {failed} problem(s), see above.')
    return failed


if __name__ == '__main__':
    if sys.argv[1:] == ['setup']:
        sys.exit(1 if setup() else 0)
    if sys.argv[1:] == ['shelves']:
        text = sys.stdin.read()
        try:
            text, done = convert(text)
            print(f'Updated {done} IMDb tiles. Now import in Strand and choose Overwrite.', file=sys.stderr)
        except ValueError:
            print('That is not a Strand setup, so nothing was changed. Use Copy to Clipboard in Strand first.', file=sys.stderr)
        sys.stdout.write(text)
        sys.exit()
    token = os.environ.get('TMDB_ACCESS_TOKEN', '').strip()
    if not token or not LISTS.exists():
        sys.exit('Not set up yet: run "python3 refresh/imdb-genres.py setup" on your own computer first.')
    sys.exit(1 if fill(Tmdb(token, key=os.environ.get('TMDB_API_KEY', '').strip())) else 0)
