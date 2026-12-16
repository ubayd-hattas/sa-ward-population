# Private ward map

Written 23 November 2026 for task T5.4m and rewritten 16 December 2026 for task G9. Decisions P11 and P24 record the design. This is an internal guide. It is not public copy.

The map draws all 4,468 wards of the 2020 boundaries on Ubayd's own laptop. It uses simplified MDB ward outlines. MDB's reply is not filed, so its terms are unknown (decisions L2 and W12): the map is never published, never deployed and never shared.

## What it contains

- A coloured map of every ward, coloured by how the model estimate compares with the Stats SA ward-level estimate, in five classes (more than 25% below, 10% to 25% below, within 10%, 10% to 25% above, more than 25% above) and one grey for a ward with no figure to compare.
- A second colour mode, "Held-out log error of the national model (private)", when `ward_residuals.json` is present (decisions M25, P18). It is the out-of-fold log error of every ward from `data/processed/errors/residuals_district_5fold.parquet`, with the same classes on the ratio of the estimate to the Stats SA figure. This is the private residual map of R2 item 6. Run on real data on 16 December 2026, every one of the 4,468 wards falls in the same class in both modes, because the published estimate is the out-of-fold one. The residual mode adds the log error itself in the ward panel.
- A province picker, a search box (municipality, ward number or ward code, in ward code order, first 50 shown) and the same ward card as the lookup page: model estimate with its 90% interval, the Stats SA figure, the difference sentence and the neutral caveat. There is no table of all wards and no ranking (W3). The colour key lists classes with no counts.
- A red banner: "Private view: contains MDB ward geometry, do not publish or share".
- A provisional credit line, "Ward boundaries: Municipal Demarcation Board", from `MDB_CREDIT_PROVISIONAL` in `web/src/lib/privateMap.ts`. MDB's reply is not filed, so the wording MDB asked for is unknown. Replace this line with MDB's own wording when the reply is quoted in `docs/data-sources.md` and its terms are recorded under L2. Do not invent terms.
- No basemap. There are no tiles, fonts or sprites, so the page makes no request except to its own computer: the page files, the site's `data/wards.json`, the outline index, nine province files, the residuals file and MapLibre's worker file.

The ward figures come from the site's own `data/wards.json`, which `prepare-data` writes from the release folder. Only the outlines and the residuals are private.

## How it is kept out of the public site

- The outlines are written only by `uv run python -m wardpop.ingest.outlines`, to `data/private-map/` (git-ignored). The script refuses an output folder not called `private-map`. It is not a stage of `wardpop all` and the release export does not know it exists.
- The `/map` route lives in `web/src/app/map/page.private.tsx`. Next only treats that as a page when `NEXT_PUBLIC_PRIVATE_MAP` is `1` (see `web/next.config.mjs`). With the variable unset the file is ignored, so the normal build holds no route, no MapLibre code, no geometry and no mention of the variable. `web/tests/site.test.ts` checks that on every test run, and `web/tests/privateMap.test.ts` checks that MapLibre is imported only by `PrivateMap.tsx`, that component only by the private route, and that nothing links to `/map`.
- The private build writes to `web/out-private/`, never `web/out/`. The files it reads are copied to `web/public-private/`. Both folders are in `.gitignore` and in `web/.vercelignore`. That ignore file only matters when the `web/` folder itself is deployed. It does nothing for `vercel deploy web/out`, which uploads `web/out` alone, so the real guard is that the private build never writes there.
- `web/scripts/prepare-private-map.mjs` stops unless the variable is `1`, and refuses `web/public/` and `web/out/` as destinations. It also checks that the nine files hold exactly the wards in `web/public/data/wards.json` and that the residuals cover every ward.
- `web/scripts/check-out.mjs` still refuses a `.geojson` file anywhere in `web/out/`. It also refuses any `map/`, `map-worker/`, `private-map/` or `outlines/` path, and any text that mentions MapLibre, the flag name, the banner text or an unquoted `coordinates: [`. It runs in every real `npm run build`, not only in the tests.

## Run it on localhost (PowerShell)

From the repository root. The first command writes `data/private-map/`. It reads `data/interim/wards_2020.parquet`, `data/release/v0.9.0/ward_estimates_2022.parquet` and `data/processed/errors/residuals_district_5fold.parquet`, so run `uv run wardpop all` first if any is missing.

```powershell
uv run python -m wardpop.ingest.outlines
cd web
npm ci
npm run build:private
npm run serve:private
```

Open `http://localhost:4173/map/`. Stop the server with Ctrl+C. The server listens on 127.0.0.1 only. To use another port:

```powershell
$env:PORT = "4180"; npm run serve:private
```

`build:private` reads the site data from `../data/release/v0.9.0` and the outlines from `../data/private-map`. To read from elsewhere:

```powershell
$env:NATIONAL_RELEASE_DIR = "C:\path\to\data\release\v0.9.0"
$env:PRIVATE_MAP_DIR = "C:\path\to\data\private-map"
npm run build:private
```

To try the map on invented data (twelve squares, no real wards):

```powershell
$env:PILOT_USE_FIXTURE = "1"
npm run build:private
Remove-Item Env:PILOT_USE_FIXTURE
npm run serve:private
```

Leave `NEXT_PUBLIC_PRIVATE_MAP` unset in your shell. `build:private` sets it for its own child processes. If it is set when you run `npm run build`, the build goes to `out-private/`, and both `clean-out` (the first step of `npm run build`) and `check-out` (the last) stop with exit code 1 and say so, so a stale `web/out/` is never checked and passed. `npm run build` deletes `web/out/` before it starts. Both builds write `web/public/data`, so run the normal build last.

## Library choice

`maplibre-gl` 6.17.0, pinned exactly, from the npm registry. It is the official package of the MapLibre project (repository `github.com/maplibre/maplibre-gl-js`, BSD-3-Clause licence, recorded in `docs/data-sources.md`). 6.17.0 was published on 7 November 2026, more than two weeks before it was added. It has no basemap of its own and makes no request unless the style asks for one, and the style here has a single background layer. It runs its drawing in a web worker file, which `build:private` copies from `node_modules` into `web/out-private/map-worker/`, so nothing is read from a CDN.

## What must never happen

- Deploy `web/out-private/` or `web/public-private/` anywhere: not a Vercel preview, not production, not a static host, not a shared drive. See `docs/deploy.md`.
- Post, share or send a screenshot that shows the outlines, even cropped or blurred. A screenshot is a figure with boundaries (decision L2).
- Commit the geojson, the residuals or any private folder.
- Add MDB geometry anywhere public, in any form: simplified outlines, tiles, a hex grid traced from them, one dot per ward. Decision L2 stands until MDB's reply is filed and its terms are recorded.
- Set `NEXT_PUBLIC_PRIVATE_MAP` in a CI job, a Vercel project setting or any build that makes `web/out/`.
- Link to `/map/` from the public site.

## If something looks wrong

- "The map data could not be loaded": the outline files are missing from `web/out-private/private-map/outlines/`. Run the outline script, then `npm run build:private` again.
- A red message that one province's outline file did not load: the other provinces are still drawn and every ward is still listed. Use "Try again", or rebuild.
- A blank map with a red message under it: the page could not start WebGL. The search still works.
- Outlines look slightly off along shared edges: each ward is simplified on its own with a 250 m tolerance, so a thin gap or overlap can appear. Sizes and area change per province are in `docs/data-sources.md`. The file is for looking, not for measuring.
