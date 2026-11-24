# Review RP, redeploy of the pilot site, 23 November 2026

Reviewer: Opus at xhigh, in a fresh session that wrote none of the code or copy under review. Worktree at `main` 76b179d (CI run 45219302742 green). Sections applied: C (intervals and coverage wording, including the municipal summary), D (framing, every page), E (licence and attribution), and RP item 5 (deploy plan) for the redeploy.

The live site (`https://sa-ward-population.vercel.app`, deployed 21 November from `web/out`) serves `pilot-0.1.0`. Since then `main` gained: author and contact on the About page, `web/public/vercel.json` response headers (P10), the "Release written" footer, the whole-province municipal summary (M23, W11), release `pilot-0.2.0`, and stricter `prepare-data` and `check-out` guards.

Data access: read only. I listed the top level of `data/release/` in the main checkout and of the municipal worker's `data/release/pilot-0.2.0/`, and read `results.json` and `manifest.json` from the worker's folder. I read municipality codes and names from `data/interim/municipal_population_2022.parquet` for the scan. No `private/` folder was opened (two `ls` listings show it as an entry, nothing inside was listed or read). No per-ward estimate or interval file was opened. No code, test, mark, data or decision was changed. No deploy command was run.

## Verdict

**GO WITH CHANGES.** No blocker. The pages built from the `pilot-0.2.0` export hold the W7 header, the exact W4 sentence, `noindex, nofollow` and "2022" in every title; the municipal summary names no place and its wording matches M23 and W11; the 82.5% ward coverage miss is stated plainly on the results and method pages; `out/` holds no private path, ward code, municipality code or name, or geometry.

The redeploy may go ahead once these four things are done. None needs a code change.

1. **`pilot-0.2.0` does not exist on the laptop.** `data/release/` in the main checkout holds only `pilot-0.1.0`, and `data/processed/predictions/` has no `municipal_pilot_wc.*` files. `npm run build` reads `../data/release/pilot-0.2.0` by default (`web/scripts/prepare-data-lib.mjs` line 11), so the build will stop at `prepare-data` until Ubayd runs the municipal step and the export (commands below). The export refuses to run without the municipal meta file (`src/wardpop/export/pilot.py` line 199), so `wardpop export --pilot` alone, as `docs/deploy.md` says, is not enough. I reviewed the worker's export, whose input hashes all equal the main checkout's stored files (see "What was checked"), so Ubayd's own run should give the same `results.json`, SHA-256 `898d90f32ff6a9cf61f6c564edd2470f4266d5728d7f82e2782572d90b01ff4f`. If it does not, stop: the site would then show numbers this review has not seen.
2. **Delete `web/out` before building, and deploy only after the build prints the `check-out` line.** The main checkout still holds the 21 November `web/out` (`pilot-0.1.0`, no `vercel.json`). If `prepare-data` stops, that old folder stays, and the deploy command would upload it without complaint.
3. **Use an explicit preview flag.** `docs/deploy.md` step 3 gives `vercel --project sa-ward-population --scope ubayd-hattas-projects web/out` with no target. That is the command that went to production on 21 November. The lesson at the bottom of `deploy.md` says to use `--target preview`, but `vercel deploy --help` for the installed CLI (66.6.0) lists no `--target` option. It lists `--environment <ENVIRONMENT>` ("Environment to deploy to: production, preview, or a custom environment") and `--prod` ("shorthand for `--environment production`"). Use `--environment preview`.
4. **Ubayd's yes to this redeploy is written in `docs/deploy.md` with the date** (RP item 5). The 21 November yes covered the first deploy.

## Commands for the redeploy

All in Git Bash on the laptop, from the main checkout root. Every step marked Ubayd is his to run. I ran none of the `vercel deploy` commands.

**1. Release files (Ubayd).**

```
git switch main
git pull
uv sync
uv run wardpop train --model municipal --no-write-results
uv run wardpop export --pilot
sha256sum data/release/pilot-0.2.0/results.json
```

The `train` command prints the summary table: it must read 25, 22, 3, 0, 469%, 14.4%. `--no-write-results` leaves `docs/results.md` alone (on Windows a rewrite can change line endings and dirty the checkout). The hash must be `898d90f32ff6a9cf61f6c564edd2470f4266d5728d7f82e2782572d90b01ff4f`.

**2. Build (Ubayd or Claude).**

```
cd web
rm -rf out .next
npm ci
npm run build
sha256sum out/data/results.json
ls out
cd ..
```

The build must print `prepare-data: copied results.json and manifest.json from ...\data\release\pilot-0.2.0` and `check-out: out/ holds no private path, ward key, geometry key or extra data file`. The hash must match step 1, and `ls out` must show `vercel.json`.

**3. Optional: list what would upload, without uploading (Ubayd).** The help text says `--dry` inspects "source files without uploading or creating a deployment" and that non-TTY output "includes every file as JSON".

```
vercel deploy web/out --dry --json --project sa-ward-population --scope ubayd-hattas-projects
```

Expect the files of `web/out` (38 in my build) and nothing from outside it.

**4. Preview (Ubayd).**

```
vercel deploy web/out --environment preview --project sa-ward-population --scope ubayd-hattas-projects
```

Open the printed URL while logged in to Vercel (previews are behind Vercel Authentication, so plain `curl` gets a login response). Look at all three pages at phone width (360 to 390 px) and desktop width. In the browser's developer tools, Network tab, the page response should carry `x-robots-tag: noindex, nofollow`, `x-content-type-options: nosniff` and `referrer-policy: strict-origin-when-cross-origin`. If the headers are missing, the CLI may not have read `web/out/vercel.json` as config; the global option `-A, --local-config <FILE>` names the config file explicitly. I did not test either case.

Do not add `--verify`: the help says it "creates the project's Protection Bypass for Automation secret if missing", which changes the project's protection settings. Do not add `--yes`. Type the project name exactly: the help says a missing project name "is created".

**5. Production (Ubayd, needs his yes).** Upload the same `web/out` folder, not rebuilt in between.

```
vercel deploy web/out --prod --project sa-ward-population --scope ubayd-hattas-projects
```

`vercel promote <preview URL>` also exists. I did not check what it does with a preview made from a plain-folder upload, so the plan uploads the folder again.

**6. Checks after production (anyone).** In Git Bash. In Windows PowerShell 5.1 `curl` is an alias for `Invoke-WebRequest` and `grep` does not exist, so the checks in `deploy.md` fail there; use Git Bash, or `curl.exe` with `Select-String`.

```
B=https://sa-ward-population.vercel.app
curl -sI $B/ | grep -i -E "^HTTP|x-robots-tag|x-content-type-options|referrer-policy"
curl -sI $B/about/ | grep -i -E "^HTTP|x-robots-tag"
curl -sI $B/data/results.json | grep -i -E "^HTTP|x-robots-tag|x-content-type-options|referrer-policy"
curl -s $B/data/results.json | grep -o '"model_version": "[^"]*"'
curl -s $B/data/manifest.json | grep -c private_files
curl -s $B/ | grep -c data-municipal-statement
for p in data/ward_estimates.json private/ward_estimates.json data/private/ward_estimates.json ward_estimates.json data/schema.json; do printf "%s " "$p"; curl -s -o /dev/null -w "%{http_code}\n" "$B/$p"; done
curl -s -o /dev/null -w "%{http_code}\n" $B/vercel.json
curl -s $B/robots.txt
```

Expected: status 200 and the three headers on `/`, `/about/` and `/data/results.json`; `"model_version": "pilot-0.2.0"`; `0` for `private_files`; `1` for the municipal statement; `404` for all five ward and schema paths; `robots.txt` reading `User-agent: *` and `Allow: /`. For `/vercel.json`, record what comes back: a 200 would show only the three header rules, which is harmless. Pages use trailing slashes (`trailingSlash: true`), so `/about` without one answers with a redirect.

Rolling back: `vercel rollback` returns to the previous production deployment, which is `pilot-0.1.0` (`deploy.md`, "Rolling back").

## Should change

These become tasks. None holds the redeploy beyond the four conditions above.

1. **`docs/deploy.md` is out of date for the redeploy.** Step 3 has no `--environment preview`; the lesson in "Your yes" names `--target preview`, which the 66.6.0 help does not list; "Before the first deploy" item 2 leaves out `wardpop train --model municipal`; step 1 does not delete `web/out` first; the curl checks need Git Bash. The commands above can replace steps 1 to 4 and the checks.
2. **Ubayd's approval of his name and contact address is recorded only in the PR #44 description** ("Ubayd approved publishing the name and email"). Nothing in `docs/` records it. A line in `deploy.md` or `decisions.md` would keep it with the project if the PR is ever hard to find.
3. **The municipal table has no line saying what "below" and "above" mean.** The ward section explains it ("Below counts wards whose Stats SA figure is under the interval, so the model ran high there", `web/src/app/page.tsx` lines 254 to 259); the municipal section does not. One sentence would do: below means Stats SA's total is under the interval, so the model estimate ran high.

## Findings by section, with evidence

### C. Intervals and coverage wording

- **Ward coverage miss, stated plainly.** Results page: "Coverage over all 406 wards is 82.5%. That missed the 88 to 92% target. The median interval is 278% of the estimate wide." Method page: "Coverage of the 90% interval over all 406 pilot wards was 82.5%. That missed the 88 to 92% target." followed by the six-district caveat (RP should-change 7 is done). Cape Town's 46.6%, 62 above and 0 below, is on both pages.
- **Measured, not guaranteed.** On the results page three times and the method page once (my scan of visible text). No page uses "guarantee" any other way.
- **Model error only.** The sentence is under the ward coverage table, in the municipal list and on the method page.
- **Municipal summary against M23 and W11.** The page shows 25 municipalities, 22 inside, 3 below, 0 above, 88.0%, median width 469%, median municipal error 14.4%: the counts W11 allows and nothing more. Beside them: "Coverage is measured in held-out districts, not guaranteed. There is no target for it: the rule was fixed before the first run and is kept whatever coverage comes out." / "With 25 municipalities these counts are rough: one municipality moves coverage by about 4 points." / "Results are given for the whole province only. No district or municipality is listed." / "The interval covers model error only. It does not cover uncertainty in Stats SA's figures or in the census itself." / "A difference between a model estimate and a Stats SA total shows that two methods disagree. It does not show which is closer." The W4 sentence sits under the municipal table. The intro says how each width is set ("set only from the municipalities in the other districts"), which is checklist C3 in words.
- **Numbers trace.** 22 + 3 + 0 = 25 and 22 / 25 = 0.88 (my arithmetic on `results.json`). Every municipal figure equals `docs/results.md` lines 93 to 99. The median municipal error in `municipal_summary` equals the LightGBM row's `median_abs_municipal_error` exactly (0.14418684914709323). Apart from `municipal_summary` and `model_version`, the `pilot-0.2.0` `results.json` is identical to `pilot-0.1.0`'s, key by key, so every ward figure is unchanged since the RP review recomputed them.

### D. Framing

- **Per page** (my own scan in the scratchpad, `scan_out.py`, reading `out/` HTML and the W4 sentence straight from the W4 row of `decisions.md`, not from the site code):

| Page | "2022" in title | W7 header | W4 sentence | robots meta |
|---|---|---|---|---|
| `index.html` (results) | yes | yes | 7 times (top, 4 tables, 2 chart captions) | noindex, nofollow |
| `method/index.html` | yes | yes | once | noindex, nofollow |
| `about/index.html` | yes | yes | once | noindex, nofollow |
| `404.html`, `404/index.html`, `_not-found/index.html` | yes | yes | once | noindex, and noindex, nofollow |

- **Banned phrases.** My parser read 17 phrases from the right-hand column of the wording table in `responsible-ai.md`, the same set `tests/test_copy.py` reads. None appears in the visible text of any built page. `test_copy.py` passes in the full suite.
- **Read by eye.** I read the full visible text of the results, method, about and 404 pages from the real-data build. No ranking of places: the only sorted chart orders methods by error; districts are listed by code. No sentence says which figure is closer to the truth. No column, series or colour mixes official figures with model estimates. Stats SA is credited by product name beside its figures, including the municipal totals ("Census 2022, which Stats SA's ward-level small area population estimates add up to"), which matches `docs/data-sources.md` line 133.
- **About page claims.** One sentence on the author (name, first-year BSc in Computer Science, Statistics and Data Science, University of Cape Town), then "This is an independent project. It is not affiliated with Stats SA, the University of Cape Town or the Municipal Demarcation Board, and it is not an official statistic.", then a mailto link and "The pilot is quiet and not for general sharing yet." No title, award, role or number beyond that. The degree name is more than "a first-year BSc student at UCT"; it matches how Ubayd describes himself, and PR #44's description says the copy was approved, but the record of approval covers name and address only (Should change 2).
- **Quiet pilot (W5).** `robots.txt` is `User-agent: *` / `Allow: /`. `gh search code` for "sa-ward-population" across `ubayd-hattas` repos, and for "ward-population" in `SA_DataHub` and `Ubayds_Website`, found nothing outside this repo.

### E. Licence and attribution

- **`LICENSE-DATA.md` against the About page.** No TODO in the file. The About page carries all six attribution lines (Stats SA with product name and the no-selling condition, Open Buildings under CC BY 4.0, WorldCover, VIIRS, GHSL R2023A, SRTM with DOI), MIT for code and CC BY-NC 4.0 for computed columns, in line with the file and decision L1.
- **Geometry and private data in `out/`.** Real-data build: 38 files (6 `.html`, 17 `.txt`, 11 `.js`, 1 `.css`, 3 `.json`). JSON files are exactly `data/results.json`, `data/manifest.json` and `vercel.json`. No path has a `private` part, no file is `.geojson`, `.pmtiles`, `.fgb`, `.csv`, `.parquet`, `.shp`, `.gpkg` or `.svg`. No `geometry`, `coordinates`, `ward_id`, `ward_code`, `muni_code`, `muni_name`, `lat`, `lon` or `bbox` key. No `WC0xx` code. None of the 24 local municipality names (Matzikama to Beaufort West) appears in any HTML, RSC `.txt`, JS or JSON file. "Cape Town" appears as the CPT district label, as before, and in "University of Cape Town". The only 8-digit runs are `20261002` inside the React version string `19.3.0-canary-278794d7-20261002`. The served `manifest.json` has no `private_files` key. No `statssa.gov.za` anywhere in `out/`.
- **Tracked files.** `git ls-files data` lists `data/raw-manifest.json` only; the only tracked CSVs are the three synthetic fixtures in `tests/fixtures/superweb/`; `.env` is not tracked.
- **The contact address on a public page.** The Gmail address is in `about/index.html` and in the About page's RSC payload files (`about/index.txt`, `about/__next._full.txt`, `about/__next.about/__PAGE__.txt`). The production alias needs no login, so anyone with the link, and any scraper that ignores `noindex`, can collect it. Obfuscation is not needed for a quiet pilot and Ubayd approved publishing it. Taking it down later needs a redeploy, and copies already collected stay collected.

### Response headers file (P10)

`web/public/vercel.json` (copied to `out/vercel.json`) is valid JSON with one `headers` rule: `"source": "/(.*)"` and three `{key, value}` pairs. Vercel's [vercel.json reference](https://vercel.com/docs/project-configuration/vercel-json) (page `last_updated` 2026-08-14, read 23 November 2026) gives the header rule as `source` ("A pattern that matches each incoming pathname"), `headers` ("A non-empty array of key/value pairs"), optional `has` and `missing`, and uses `"source": "/(.*)"` as its own all-paths example. The file matches that shape. The page says the file "should be created in your project's root directory" and does not say how a CLI deploy of a plain folder treats it, so whether the headers are applied is only known after the preview (step 4). The page also does not say whether `/vercel.json` itself is served.

## Notes

1. **A zero count tells every municipality something.** With 0 above the interval for the whole province, a reader learns that no municipality's Stats SA total is above its interval, Cape Town included. That is a one-sided partial outcome for each named place, the weaker form of the "uniform outcome" case in `docs/agent-lessons.md` (M23, PR #43). It comes with publishing the three counts W11 chose, and the full outcome of any one municipality stays hidden. Recorded for Ubayd; no change asked.
2. **88.0% equals the low end of the ward target band.** The same page draws the 88 to 92% band for wards. The municipal list says there is no target, so this is a reading risk only.
3. **The 469% width beside a 14.4% error is not explained on the page.** `docs/results.md` lines 106 to 111 explain it (18 to 24 calibration municipalities, so the rank rule picks the largest or second-largest score). A reader of the site sees only the two numbers.
4. **Method page.** "Every estimate is shown with an interval" sits on a site that shows no ward or municipal estimate, and the method page does not mention the municipal intervals. Neither breaks a rule.
5. **Still open from the first RP review (notes 4 and 5).** The results lede says "Every figure here is a model estimate" on a page that also shows baselines, Stats SA medians and municipal counts; the About page prints the disclaimer twice; it points readers to `LICENSE-DATA.md` "in the project repository", which is private (L8); MDB is now named, but only in the non-affiliation sentence, not as the source of the 2020 ward boundaries behind the ward-area input.
6. **The public manifest lists a hash for `schema.json`, which is not served.** Harmless; a reader cannot check that one.
7. **Licence of the municipal counts.** `LICENSE-DATA.md` lists the computed columns as model estimates, intervals, constrained estimates, settlement type and model version, and puts "anything derived directly from" Stats SA figures under Stats SA's terms. Coverage counts compare both. Both sets of terms require credit and forbid selling, so the gap has no practical effect. R3 or R4 could name evaluation figures in the file.
8. **`docs/progress-log.md` has no line for PRs #34 to #42 or #44 to #47** (checklist G4, outside this review's sections).

## What was checked, and how

- **Python checks** on this worktree: `uv run ruff check . && uv run ruff format --check . && uv run mypy src && uv run pytest -p no:warnings -o addopts="" -q` printed "All checks passed!", "119 files already formatted", "Success: no issues found in 51 source files", "525 passed, 16 skipped in 365.67s (0:06:05)", exit 0.
- **Web checks** in `web/`: `npm ci` ("found 0 vulnerabilities"); `npm run typecheck` exit 0; `npm run lint` exit 0; `npm test` "Test Files 4 passed (4)", "Tests 121 passed (121)", exit 0.
- **Fixture build:** `rm -rf out .next && PILOT_USE_FIXTURE=1 npm run build`, exit 0; routes `/`, `/_not-found`, `/about`, `/method`; postbuild printed the `check-out` clean line.
- **Real-data build from the worker's export:** `PILOT_RELEASE_DIR=<worker worktree>/data/release/pilot-0.2.0 npm run build`, exit 0; `prepare-data` copied from that folder; `check-out` clean line printed. `out/data/results.json` SHA-256 equals the release file and the manifest's `files` entry (`898d90f3...ff4f`); `schema.json` SHA-256 equals its manifest entry (`6e593883...fcf9`).
- **Same inputs as the laptop.** Every `inputs` hash in the worker's `manifest.json` equals the SHA-256 of the main checkout's file of the same name (`gbm_pilot_wc.parquet`, `intervals_pilot_wc.parquet` and its meta, `gbm_pilot_wc.meta.json`, `baselines_pilot_wc.meta.json`, `gbm_random_5fold.meta.json`, `municipal_population_2022.parquet`, `ward_population_2022.parquet`, `wards_2020.parquet`), and `intervals_pilot_wc_calibration.parquet` is byte-identical in both. `municipal_pilot_wc.meta.json` exists only in the worker's checkout; its hash equals the manifest entry.
- **Scan of `out/`:** `scan_out.py` in the scratchpad, separate code that does not import the site's checks. Results under C, D and E above.
- **CLI help:** `vercel --version` (66.6.0), `vercel --help`, `vercel deploy --help`, `vercel promote --help`, `vercel curl --help`. Help output only.
- **Vercel docs:** the vercel.json reference page, as cited above.

## Not checked

- **Ubayd's own `pilot-0.2.0` export.** It does not exist yet. I reviewed the worker's export and showed its inputs equal the laptop's files; the hash check in step 1 closes the gap.
- **A recompute of the municipal coverage from stored predictions.** It needs the per-ward estimate files, which I left closed under this review's instruction not to open the ward table. I checked the published counts against `docs/results.md`, their arithmetic, and the match of the municipal error with the model row. The municipal method itself was reviewed on PR #43.
- **The site in a browser** at phone or desktop width, and keyboard use. The web tests check tap targets, focusable table regions and the skip link in the built HTML, but nobody has looked at the municipal section on a phone.
- **Whether Vercel applies `out/vercel.json` from a plain-folder CLI deploy, whether `/vercel.json` is served, and what `vercel promote` does with a preview.** Step 4 and the checks in step 6 answer the first two.
- **Any deploy or dry-run command.** Not run, by instruction.
- **Vercel's current Hobby terms.** Not read in this review (`deploy.md` "Not checked" still lists them).

## New standing decisions proposed (for Ubayd; none made here)

1. A redeploy of the pilot runs a preview with `--environment preview` first and goes to production only with Ubayd's yes written in `docs/deploy.md`, each time.
2. Ubayd's name, degree line and contact address on the About page are approved for the public pilot (record the date of his approval).
