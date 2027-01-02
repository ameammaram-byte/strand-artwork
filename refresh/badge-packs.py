"""Build one badge pack for every choice in the badge picker on the website.

Reads badges/badges-v2.json, writes badges/packs/. Run it again after changing the main pack:
    python3 refresh/badge-packs.py
"""
import itertools, json, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / 'badges' / 'packs'
CACHE = {'cached', 'uncached'}

# (name used in the link, title, explanation, badges shown as examples, which badges it covers)
OPTIONS = [
    ('debrid', 'Debrid and server names', 'TorBox, Real-Debrid, media server, local file', ['torbox', 'realdebrid'],
     lambda b: b['groupId'] == 'delivery' and b['id'] not in CACHE),
    ('cached', 'Cached or not', 'If the file is ready to stream right away', ['cached', 'uncached'],
     lambda b: b['id'] in CACHE),
    ('services', 'Streaming services', 'Netflix, Disney+, NRK TV and more, when the file name says so', ['netflix', 'disney'],
     lambda b: b['groupId'] == 'service'),
    ('languages', 'Languages', 'Audio languages with flags', ['lang-en', 'lang-no'],
     lambda b: b['groupId'] == 'language'),
    ('subtitles', 'Subtitles', 'Subtitle languages with flags', ['sub-en', 'sub-no'],
     lambda b: b['groupId'] == 'subtitles'),
    ('editions', 'Editions and release info', "Extended, director's cut, IMAX, proper, repack", ['imax', 'extended'],
     lambda b: b['groupId'] in ('edition', 'release')),
    ('filetype', 'File type and live TV', 'MKV, MP4, live, replay', ['mkv', 'live'],
     lambda b: b['groupId'] in ('container', 'live')),
]


def main():
    pack = json.loads((ROOT / 'badges' / 'badges-v2.json').read_text())
    ids = {b['id'] for b in pack['filters']}
    owner = {}
    for b in pack['filters']:
        hits = [o[0] for o in OPTIONS if o[4](b)]
        assert len(hits) < 2, b['id']
        owner[b['id']] = hits[0] if hits else None
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob('*.json'):
        old.unlink()
    names = [o[0] for o in OPTIONS]
    for n in range(1, len(names) + 1):
        for off in itertools.combinations(names, n):
            filters = [b for b in pack['filters'] if owner[b['id']] not in off]
            used = {b['groupId'] for b in filters}
            out = {'filters': filters, 'groups': [g for g in pack['groups'] if g['id'] in used]}
            name = 'badges-basics' if n == len(names) else 'badges-no-' + '-'.join(off)
            (OUT / (name + '.json')).write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')))
    options = []
    for key, title, text, show, _ in OPTIONS:
        assert set(show) <= ids, (key, set(show) - ids)
        options.append({'key': key, 'title': title, 'text': text, 'show': show,
                        'count': sum(o == key for o in owner.values())})
    (OUT / 'index.json').write_text(json.dumps({'total': len(ids), 'options': options}, ensure_ascii=False, indent=1))
    print(2 ** len(names) - 1, 'packs written,', sum(o is None for o in owner.values()), 'badges are always on')


if __name__ == '__main__':
    main()
