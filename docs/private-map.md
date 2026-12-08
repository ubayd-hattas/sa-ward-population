# Private ward map

Written 23 November 2026 for task T5.4m. Decision P11 records the design. This is an internal guide. It is not public copy.

The map draws the 406 Western Cape pilot wards as a coloured map, for Ubayd to look at on his own laptop. It uses simplified MDB ward outlines. MDB gives no licence to redistribute them (decision L2), so the map is never published, never deployed and never shared.

## What it contains

- A choropleth of the 406 wards, coloured by either the model estimate compared with the Stats SA figure, or the model estimate per km2.
- A third colour mode, "National model, held-out log error", when the release folder holds `private/ward_residuals.json` (decisions M25, P18). It shows each pilot ward's out-of-fold log error from the national model on the district-grouped folds, read from `data/processed/errors/` (written by `uv run wardpop evaluate`). The classes use the same 10% and 25% marks as the difference colours, on the ratio of the estimate to the Stats SA figure. Run `uv run wardpop evaluate` before the export, or the mode is missing. It covers the 406 pilot wards only, because the outlines do.
- A legend, a tooltip on hover, and a panel for the selected ward. The model estimate is shown with its 90% interval. The Stats SA figure is labelled on its own line. The difference is labelled "Estimate minus Stats SA figure" and the panel says it does not show which figure is closer.
- A table of all 406 wards in ward code order (not ranked, decision W3) with a filter box. Each row has a button that selects the ward on the map. The table is the keyboard route to everything the map shows.
- A red banner: "Private view: contains MDB ward geometry, do not publish or share".
- The pilot sentence (W4) and "Independent model estimate, not an official statistic" (W7).
- No basemap. There are no tiles, fonts or sprites, so the page makes no request except to its own computer: the page files, the two data files and MapLibre's worker file.

## How it is kept out of the public site

- The geometry is written only by `wardpop export --pilot --with-private-map`, to `private/wards_wc_simplified.geojson` inside the release folder. A plain `wardpop export --pilot` writes no geometry, reads none, and deletes a map file left there by an earlier flagged run. The manifest and the three public files never mention the map file.
- The `/map` route lives in `web/src/app/map/page.private.tsx`. Next only treats that as a page when the environment variable `NEXT_PUBLIC_PRIVATE_MAP` is `1` (see `web/next.config.mjs`). With the variable unset the file is ignored, so the normal build holds no route, no MapLibre code, no geojson and no mention of the variable. `web/tests/site.test.ts` checks that on every test run.
- The private build writes to `web/out-private/`, never `web/out/`. The two files it reads are copied to `web/public-private/`. Both folders are in `.gitignore` and in `web/.vercelignore`. That ignore file only matters when the `web/` folder itself is deployed. It does nothing for `vercel deploy web/out`, which uploads `web/out` alone, so the real guard is that the private build never writes there.
- `web/scripts/prepare-private-map.mjs` stops unless the variable is `1`, and refuses `web/public/` and `web/out/` as destinations.
- `web/scripts/check-out.mjs` still refuses a `.geojson` file anywhere in `web/out/`. It also refuses any `map/`, `map-worker/` or `private-map/` path, and any text that mentions MapLibre, the flag name, the banner text or an unquoted `coordinates: [`. It runs in every real `npm run build`, not only in the tests.

## Run it on localhost (PowerShell)

From the repository root. The first command writes the release folder, with the map file under `private/`.

```powershell
uv run wardpop export --pilot --with-private-map
cd web
npm ci
npm run build:private
npm run serve:private
```

Open `http://localhost:4173/map/`. Stop the server with Ctrl+C. The server listens on 127.0.0.1 only. To use another port:

```powershell
$env:PORT = "4180"; npm run serve:private
```

`build:private` reads `../data/release/pilot-0.2.0`. If the release folder has a different version, point it there first:

```powershell
$env:PILOT_RELEASE_DIR = "../data/release/pilot-<version>"
npm run build:private
```

To try the map on invented data (six squares, no real wards):

```powershell
$env:PILOT_USE_FIXTURE = "1"
npm run build:private
Remove-Item Env:PILOT_USE_FIXTURE
npm run serve:private
```

Leave `NEXT_PUBLIC_PRIVATE_MAP` unset in your shell. `build:private` sets it for its own child processes. If it is set when you run `npm run build`, the build goes to `out-private/`, and both `clean-out` (the first step of `npm run build`) and `check-out` (the last) stop with exit code 1 and say so, so a stale `web/out/` is never checked and passed. `npm run build` deletes `web/out/` before it starts.

## Library choice

`maplibre-gl` 6.17.0, pinned exactly, from the npm registry. It is the official package of the MapLibre project (repository `github.com/maplibre/maplibre-gl-js`, BSD-3-Clause licence, maintainers include the `maplibreorg` account). 6.17.0 was published on 7 November 2026, more than two weeks before it was added. Newer 6.18.0 and 6.19.0 were under two weeks old. It has no basemap of its own and makes no request unless the style asks for one, and the style here has a single background layer. It runs its drawing in a web worker file, which `build:private` copies from `node_modules` into `web/out-private/map-worker/`, so nothing is read from a CDN.

## What must never happen

- Deploy `web/out-private/` or `web/public-private/` anywhere: not a Vercel preview, not production, not a static host, not a shared drive. See `docs/deploy.md`.
- Post, share or send a screenshot that shows the outlines, even cropped or blurred. A screenshot is a figure with boundaries (decision L2).
- Commit the geojson, the ward estimates or either private folder.
- Add MDB geometry anywhere public, in any form: simplified outlines, tiles, a hex grid traced from them, one dot per ward. Decision L2 stands until MDB gives permission in writing.
- Set `NEXT_PUBLIC_PRIVATE_MAP` in a CI job, a Vercel project setting or any build that makes `web/out/`.
- Link to `/map/` from the public site.

## If something looks wrong

- "The map data could not be loaded": the two files are missing from `web/out-private/private-map/`. Run the export with `--with-private-map`, then `npm run build:private` again.
- A blank map with a red message under it: the page could not start WebGL. The table still works.
- Outlines look slightly off along shared edges: each ward is simplified on its own with a 100 m tolerance, so a thin gap or overlap can appear. The file is for looking, not for measuring.
