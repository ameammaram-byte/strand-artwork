"""Points the IMDb Top Movies / IMDb Top Series tiles at ranked lists.

Reads Strand shelves on stdin and writes the updated shelves to stdout:
  pbpaste | python3 refresh/imdb-lists.py | pbcopy
Lists: TMDB copies of imdb.com/chart/top and imdb.com/chart/toptv, kept up to date by TMDB user Finly.
"""
import json, sys

LISTS = {
    'F3CB88FA-E810-5E59-975A-E886712FC778': (8647021, 'movie', 'IMDb Top Movies'),
    '5835B6CE-19E6-58C0-8DFB-E679D949936C': (8647022, 'tv', 'IMDb Top Series'),
}


def update(shelves):
    done = 0
    for shelf in shelves:
        group = ((shelf.get('source') or {}).get('group') or {}).get('_0') or {}
        for tile in group.get('contentSources') or []:
            if tile.get('id') in LISTS:
                number, media, name = LISTS[tile['id']]
                tile['sources'] = [{'tmdbList': {'_0': {'itemCount': 0, 'listId': number, 'listName': name,
                                                        'mediaType': media, 'sortBy': 'original'}}}]
                done += 1
    return done


if __name__ == '__main__':
    text = sys.stdin.read()
    try:
        shelves = json.loads(text)
        assert isinstance(shelves, list)
    except Exception:
        sys.stdout.write(text)
        sys.exit('The clipboard does not hold Strand shelves, so nothing was changed. Use Copy to Clipboard in Strand first.')
    count = update(shelves)
    sys.stdout.write(json.dumps(shelves, ensure_ascii=False, separators=(',', ':')))
    print(f'Updated {count} of 2 IMDb tiles.', file=sys.stderr)
