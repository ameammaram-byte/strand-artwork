# Strand artwork

Artwork for my Strand shelves, refreshed every day by `.github/workflows/refresh.yml`.

- `shelves.json`: the shelf setup to import into Strand (Settings → Shelves → Import from Clipboard).
- `hq/`: tile and background images, re-rendered daily from TMDB.
- `lang/`: translated tiles, drawn by `refresh/lang.py`. The wording is in `lang/strings.json`.
- `refresh/`: the renderer. Based on [Shipflix](https://github.com/shipflix/artwork) (MIT licence, see `refresh/LICENSE-shipflix`). Film images and data from TMDB; this product uses the TMDB API but is not endorsed or certified by TMDB.

The workflow needs a repository secret named `TMDB_API_KEY`.

**Import page:** https://ameammaram-byte.github.io/strand-artwork/ has a one-tap "Copy shelves" button.
