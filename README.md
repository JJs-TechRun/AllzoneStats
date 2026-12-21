# AllzoneStats

PWHL stats and replays: scores, standings, deep player and team stats, box scores, shot maps, and every player's shifts linked to that moment in the league's YouTube replays.

A fan-made site. Not affiliated with or endorsed by the PWHL. Stats come from the league's public stats feeds; replay links go to the league's own YouTube channel.

## How it works

- `build/site/index.src.html` is the whole page (HTML, CSS and JavaScript in one file).
- `build/fetch_league.py` pulls the season from the league's public stats feeds into `raw.json`.
- `build/build_data.py` turns that into `site/data.json` (using `sync.json`, `videos.json` and `corrections.json` for replay timing and data fixes), and `build/inline.py` puts the data into the page as `site/index.html`.
- `.github/workflows/update.yml` runs those three steps on a schedule and, when anything changed, publishes the page on the `gh-pages` branch, which GitHub Pages serves at https://jjs-techrun.github.io/AllzoneStats/

To build locally:

```sh
cd build
python3 fetch_league.py raw.json
python3 build_data.py
python3 inline.py   # writes site/index.html
```

The replay-sync scripts (`pending.py`, `capture.js`, `ocr_bits.py`, `sync_game.py`, `process_sync.py`, `assign_periods.py`) match game clocks to the replay videos and update `sync.json` and `videos.json`.

## Checking the page

`checks/` has Playwright scripts that load the built page (build/site/index.html by default, or set PWHL_SITE): `sweep.py` opens every page at desktop and phone width and reports errors or sideways overflow, `shoot.py` and `banner.py` take screenshots, and `spacing.py` flags cramped or uneven spacing.

## NHL

The site also has an NHL side (the PWHL | NHL switch at the top, or links starting `#nhl/`). `build/fetch_nhl.py` pulls the
season from the NHL's public feeds (api-web.nhle.com and api.nhle.com) and reshapes it into the same layout as the PWHL feed,
so the same `build_data.py` builds it: `python3 fetch_nhl.py nhl/raw.json && AZS_DIR=nhl python3 build_data.py` writes
`build/nhl/site/data.json`, published as `nhl.json`. Finished games are kept in `build/nhl/cache/` (a GitHub Actions cache
between runs). NHL xG comes from `build/nhl/xg_model.json`, fitted on NHL shots by `AZS_DIR=nhl python3 xg_fit.py`.
There are no replay links on the NHL side, and the NHL feed doesn't allow live scores from a web page, so NHL scores update
with the 10-minute rebuild. Not affiliated with the NHL either.
