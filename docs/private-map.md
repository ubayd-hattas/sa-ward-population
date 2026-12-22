# Private log error view

First written 23 November 2026 for the private ward map (tasks T5.4m and G9), rewritten 22 December 2026 when the map itself became public (decisions L10 and P25). This is an internal guide. It is not public copy.

The site has two builds:

| Build | Command | Folder | Map page | Deployed |
|---|---|---|---|---|
| Public | `npm run build` | `web/out/` | `/map/`: estimated population, and the difference from the Stats SA figure | Yes |
| Private | `npm run build:private` | `web/out-private/` | The same, plus `/residual-map/` | Never |

`/residual-map/` is the public map with one more colour view: the held-out log error of the national model for every ward (decisions M25, P18). It is the private residual map of R2 item 6. A red banner says "Private view: per-ward log errors, do not publish or share".

## How it is kept out of the public site

- `uv run python -m wardpop.ingest.outlines` writes the public outlines to `data/public-map/` and the log errors to `data/private-map/ward_residuals.json`. The script refuses other folder names and refuses to put one inside the other. Both folders are git-ignored.
- The route is `web/src/app/residual-map/page.private.tsx`. Next treats it as a page only when `NEXT_PUBLIC_PRIVATE_MAP` is `1` (`web/next.config.mjs`). `web/tests/wardMap.test.ts` checks that nothing else imports the log error code.
- `web/scripts/prepare-private-map.mjs` stops unless the variable is `1` and refuses `web/public/` and `web/out/` as destinations. It copies the file to `web/public-private/`, and the build copies it on to `web/out-private/private-map/`.
- `web/scripts/check-out.mjs` runs at the end of every normal build. It refuses any private path, the variable's name, the banner, the residuals file name and the view's label in `web/out/`, and any geometry other than the nine outline files and their index.

## Run it on localhost (PowerShell)

From the repository root, after `uv run wardpop all`:

```powershell
uv run python -m wardpop.ingest.outlines
```

```powershell
cd web; npm ci; npm run build:private
```

```powershell
npm run serve:private
```

Open `http://localhost:4173/residual-map/`. Stop the server with Ctrl+C. It listens on 127.0.0.1 only. `$env:PORT = "4180"` before the last command changes the port.

`build:private` reads the release folder (`NATIONAL_RELEASE_DIR` changes it), the outlines from `../data/public-map` (`PUBLIC_MAP_DIR`) and the log errors from `../data/private-map` (`PRIVATE_MAP_DIR`). `$env:PILOT_USE_FIXTURE = "1"` builds it from twelve invented wards instead. Remove the variable afterwards.

Leave `NEXT_PUBLIC_PRIVATE_MAP` unset in your shell. `build:private` sets it for its own child processes. If it is set when you run `npm run build`, the build stops with exit code 1. Both builds write `web/public/data`, so run the normal build last.

## What must never happen

- Deploy or share `web/out-private/` or `web/public-private/`, on a preview or anywhere else.
- Commit the residuals, the outlines or any private folder.
- Set `NEXT_PUBLIC_PRIVATE_MAP` in a CI job, a Vercel project setting or any build that makes `web/out/`.
- Publish the 2011 or 2016 boundaries, or any unsimplified polygon (decision L10).

## Library choice

`maplibre-gl` 6.17.0, pinned exactly, from the npm registry. It is the official package of the MapLibre project (BSD-3-Clause, recorded in `docs/data-sources.md`). 6.17.0 was published on 7 November 2026, more than two weeks before it was added. It makes no request unless the style asks for one, and the style here has a single background layer. It draws in a web worker file, which the build copies from `node_modules` to `map-worker/`, so nothing is read from a CDN.

## If something looks wrong

- "The map did not load": the outline files or the ward index could not be read. Use "Try again", or run the outline script and build again.
- A red message that one province's outline file did not load: the other provinces are drawn and every ward is still listed.
- A red message that the map could not draw: the browser could not start WebGL. The search still works.
- Outlines look slightly off along shared edges: each ward is simplified on its own with a 250 m tolerance, so a thin gap or overlap can appear. The outlines are for looking, not for measuring.
