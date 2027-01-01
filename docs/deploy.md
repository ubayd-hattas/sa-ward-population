# Deploying the pilot site

Written 21 November 2026 for task T5.2p. The site is a static export, so a deploy is "build `web/out/`, upload that folder". Ubayd runs every step marked **Ubayd** (decision P4). The first deploy ran on 21 November 2026 (see the end of this file). The redeploy steps below have not been run yet.

## Where it goes

- Vercel team: `ubayd-hattas-projects`.
- Project: `sa-ward-population`, project ID `prj_km8Bjk4MLPQQNY7zaQ61p2L44Qsm`. Created 21 November 2026 with no Git repository linked, so pushing to GitHub never deploys anything.
- Address: Vercel assigns `<project name>.vercel.app` on the first production deploy, if the name is free. This follows decision W10: no custom domain and no DNS change for the pilot.
- Protection: Vercel Authentication is on for individual deployment URLs and previews. The main `.vercel.app` address stays public. The site stays quiet by other means: `noindex, nofollow` on every page, no posts, no link from SA Data Hub (W5).

**Never deploy `web/out-private/`** (or `web/public-private/`). They belong to the private log error view and hold per-ward model errors (decisions M25 and P25, `docs/private-map.md`). Only `web/out` is ever uploaded. It holds the public map: nine simplified MDB outline files, their index and MapLibre's worker (decision L10).

## Before each deploy

1. PR #34 (RP pre-deploy changes) is merged. It changes `robots.txt` so search engines can read the `noindex` tag.
2. `data/release/pilot-0.2.0/` exists on your laptop and is current. The export refuses to run without the municipal step, so run both, in this order, from the repository root in the main checkout:

   ```
   uv run wardpop train --model municipal --no-write-results
   uv run wardpop export --pilot
   ```

   The site build reads only `results.json` and `manifest.json` from the release folder. The ward table in `private/` is never read. Check the file before going on:

   ```
   sha256sum data/release/pilot-0.2.0/results.json
   ```

   The RP redeploy review built from an export that hashed to `898d90f32ff6a9cf61f6c564edd2470f4266d5728d7f82e2782572d90b01ff4f`. If yours differs, stop and tell Claude before deploying: it means the export differs from what was reviewed. Make sure `PILOT_USE_FIXTURE` is not set in your terminal (`echo $PILOT_USE_FIXTURE` prints nothing), or the site would be built from synthetic numbers.
3. Make sure `NEW_WARDS` is not set in your terminal (`echo $NEW_WARDS` prints nothing), unless you have said yes to publishing the 2026-ward page. After the build, `web/out/new-wards` must not exist.
4. Delete the old build so a failed build can never upload it: remove the folder `web/out` (the 21 November 0.1.0 build is still there).
5. Your yes to the redeploy is written at the bottom of this file, with the date.

## Steps

All commands run from the repository root in a terminal on your laptop.

**1. Build the site from the real release (Ubayd or Claude).**

```
cd web
npm ci
npm run build
cd ..
```

The prebuild step copies the two public files into `web/public/data/` and must print a `prepare-data: copied ... pilot-0.2.0` line, not a fixture line. The postbuild step checks `web/out/` and must print `check-out: out/ holds the nine simplified outline files the map draws, and no other geometry, private path, ward key or extra data file`. If either line is missing, stop. Then confirm what will be uploaded:

```
sha256sum web/out/data/results.json
ls web/out
```

The hash must equal the one above, and `ls` must show `vercel.json`.

**2. Log in (Ubayd).** This opens your browser.

```
vercel login
vercel whoami
```

`vercel whoami` should print your account. The CLI version installed is 66.6.0.

**3. Preview first (Ubayd).** A preview is behind Vercel Authentication, so only you can open it.

```
vercel deploy web/out --environment preview --project sa-ward-population --scope ubayd-hattas-projects
```

The CLI prints a preview URL. The first deploy on 21 November became production by accident, so the preview flag is explicit here (`--environment preview`, from the installed CLI 66.6.0 help, which lists no `--target`). Check the output says Preview, not Production. Open the URL while logged in to Vercel and look at all three pages at phone and desktop width. Check the response headers on it in the browser's network tab while logged in to Vercel (the unique preview URL needs your login, so curl cannot reach it; do not use `vercel curl`, whose protection bypass has not been checked). If the headers are missing on the preview, tell Claude: the fallback is the CLI's `-A, --local-config` option. Type the project name exactly as shown and do not add `--yes`: with `--project`, a name the CLI does not know is created as a new project. If the CLI asks to set up or link a project, answer that it is the existing project `sa-ward-population`, with no framework and no build command.

**4. Production (Ubayd, needs your yes).**

```
vercel deploy web/out --prod --project sa-ward-population --scope ubayd-hattas-projects
```

Use the same `web/out` folder as the preview, with no rebuild in between. Do not add `--verify`: the CLI help says it creates a Protection Bypass for Automation secret. The CLI prints the production URL, and `sa-ward-population.vercel.app` now points at it.

## Checks after the production deploy

Run these in Git Bash. PowerShell 5.1 aliases `curl` to another command and the options below fail there. Replace the address with the one the CLI printed. Also check that the served files are the 0.2.0 release: `results.json` carries `"model_version": "pilot-0.2.0"` and a `municipal_summary` key, and `manifest.json` has no `private_files` key (`grep -c` prints 0):

```
B=https://sa-ward-population.vercel.app
curl -s $B/data/results.json | grep -o '"model_version": "[^"]*"'
curl -s $B/data/results.json | grep -c municipal_summary
curl -s $B/data/manifest.json | grep -c private_files
```

```
curl -s https://sa-ward-population.vercel.app/ | grep -i "noindex"
curl -s https://sa-ward-population.vercel.app/robots.txt
curl -sI https://sa-ward-population.vercel.app/ | grep -i -E "x-robots-tag|x-content-type-options|referrer-policy"
curl -sI https://sa-ward-population.vercel.app/data/results.json | grep -i -E "x-robots-tag|x-content-type-options|referrer-policy"
curl -sI https://sa-ward-population.vercel.app/robots.txt | grep -i -E "x-robots-tag|x-content-type-options|referrer-policy"
curl -s -o /dev/null -w "%{http_code}\n" https://sa-ward-population.vercel.app/data/ward_estimates.json
curl -s -o /dev/null -w "%{http_code}\n" https://sa-ward-population.vercel.app/private/ward_estimates.json
```

Expected: a `noindex` line, `x-robots-tag: noindex, nofollow`, `x-content-type-options: nosniff` and `referrer-policy: strict-origin-when-cross-origin` on all three header checks, a `robots.txt` that allows crawling, and `404` for both ward file paths. Then open the site at phone and desktop width and read the pilot sentence on each page.

## Rolling back

On the Hobby plan Vercel can roll back only to the immediately previous production deployment (Vercel docs, `vercel rollback`). To take the site down, remove the project's production deployment in the dashboard.

## Not checked

- Vercel's current Hobby plan terms and fair-use limits. Read them on Vercel's pricing and limits pages before you rely on the free tier, and note the date here.
- The response headers from `out/vercel.json` (decision P10) are unverified until the next deploy. Whether Vercel applies `out/vercel.json` from a plain-folder deploy is unconfirmed. Until then the site relies on the meta tag.
- Hobby plan rules about public sites that show modelled figures. Not looked at.

## Your yes

Ubayd ran the CLI on 21 November 2026 expecting a preview. The CLI made a production deployment instead and aliased `https://sa-ward-population.vercel.app`, because the project had no earlier production deployment. Ubayd accepted the result and keeps it live. Lesson: the first deploy to an empty Vercel project becomes production. Next time, pass `--environment preview` if a preview is wanted (the 66.6.0 help lists that flag and no `--target`).

Redeploy to 0.2.0 (about page, municipal summary, response headers): Ubayd's yes is not yet recorded. Write the date and "preview" or "production" here when given: ______.

National preview (G11, decision P15): 18 December 2026, from `web/out` built at merge 93e0f24 against release 0.9.0 (4,468 wards), with the exact command in step 3, no `--yes`. The CLI reported `Preview` and environment `preview`, URL `https://sa-ward-population-khuusxssx-ubayd-hattas-projects.vercel.app` (deployment `dpl_hs9TvcZuPbuJtVh8JmuFABrv5Ygf`). Without a login, `/` and `/data/wards.json` both return 302 to Vercel's sign-in. Production is unchanged: still pilot-0.1.0 (`dpl_C49gcfxgge1pPU6nPFtvJ2VACdWQ`). No map or geometry is in the build (W12). Ubayd opens the preview at validation.

Preview redeployed after the R4 change list (PR #108): 18 December 2026, from `web/out` built at merge 77d1d86 against the same release 0.9.0, with the same command. The CLI reported `Preview` and environment `preview`, URL `https://sa-ward-population-7b0xcna5q-ubayd-hattas-projects.vercel.app` (deployment `dpl_2fFU6uQvjZ1dNjmm5fkBwS3LxvQ7`). Without a login, `/`, `/method/` and `/data/wards.json` return 302 to Vercel's sign-in. Production is unchanged. This is the preview Ubayd validates.

## Live checks (21 November 2026, after the deploy)

Run with curl against `https://sa-ward-population.vercel.app`:

- `/`, `/method`, `/about`, `/robots.txt` and `/data/results.json` answer 200.
- `/data/ward_estimates.json` and `/private/ward_estimates.json` answer 404.
- The page carries `<meta name="robots" content="noindex, nofollow"/>`. `robots.txt` is `User-agent: *` / `Allow: /`.
- The unique deployment URL answers 302 (Vercel Authentication).
- No `X-Robots-Tag` header at that time, as expected. `out/vercel.json` (P10) was added afterwards and has not been seen live.

Not done: a look at the live pages at phone and desktop width.

## National launch order

Added 18 December 2026 from the R4 review ("Should change" 4 and 5). Everything above covers the pilot only. It was written when the release was v0.9.0 and nothing national was public. Every step marked **Ubayd** needs his yes in that session (decisions P4, P14, P15).

The v0.9.0 build the reviewer read is not the build that launches. Cutting v1.0.0 changes `model_version`, the manifest, the SHA-256 values on the downloads page and the link targets, because `web/src/lib/downloads.ts` builds each link from the release version.

On 22 December 2026 Ubayd approved the launch proposal, which answers steps 1, 2, 3 and 8 and the `noindex` question in step 6 (decisions L10 and P26).

Order:

1. Settled by 22 December 2026 (P26 and the 19 December answers). The step as written: settle the open decisions R4 lists: how `docs/notes/largest-differences.md` stays out of public view, whether the unpooled `settlement_type` labels stay in the public files, the three-reader read and the courtesy email (launch conditions under P14). Also decide, before the repository goes public: (a) the author email addresses in the commit history, which become public with the repository; (b) whether the ten-ward table and figure in `docs/notes/pilot-eda.md` and the ward list in `docs/notes/crosswalk-test.md` may be public.
2. Done on 22 December 2026: the file is deleted and history is not rewritten (P26). The step as written: remove or rewrite `docs/notes/largest-differences.md` before the repository goes public. It ranks named wards by size of difference (W3), shows no intervals (W2) and says national intervals do not exist yet. Deleting it leaves old copies in git history. Whether to rewrite history is Ubayd's decision.
3. Done on 23 December 2026 from commit `c0d9961`, every figure equal to v0.9.0. The step as written (needed Ubayd's yes: P22, checklist R4.4): cut the v1.0.0 release files with the real pipeline.
4. **Ubayd:** make the repository public.
5. **Ubayd:** create the GitHub Release and its tag, with every file the downloads page lists. The links on a v1.0.0 build point at v1.0.0 files, so the files must exist before the site that links to them.
6. Done in PR #114, with `noindex` and the `X-Robots-Tag` header removed (P26). The step as written: make these three copy changes in the launch build. None is changed before launch. The About page lines are true today and stop being true at launch. The Downloads line is untrue today and becomes true once the Release exists:
   - `web/src/components/DownloadsView.tsx`, about line 13: "as published on GitHub under release {version}" is untrue until the Release exists.
   - `web/src/components/AboutView.tsx`, about line 28: "not indexed by search engines and is not announced or linked from other sites" is untrue once indexing is on.
   - `web/src/components/AboutView.tsx`, about line 110: "The site is quiet and not for general sharing yet" is untrue at launch.

   Removing `noindex` is a separate decision and needs Ubayd's yes.
7. The checks in this step are one command, `uv run python scripts/check_launch.py`. Write the map outlines with `uv run python -m wardpop.ingest.outlines` (it checks them against the v1.0.0 ward table), build the site from the v1.0.0 release, then rerun the review's checks on that build before production:
   - the SHA-256 values on the downloads page against `manifest.json`;
   - `web/out/data/wards.json` and `municipalities.json` against the release CSV files, row by row;
   - the banned-phrase scan over `web/out` (the phrase list in `responsible-ai.md`; `tests/test_copy.py` skips `web/out`);
   - the geometry scan. In `web/out` the only geometry is `outlines/<PROVINCE>.geojson` for the nine provinces and `outlines/index.json` (L10). `check-out.mjs` runs at the end of every build and refuses any other geometry file, a coordinate list in any other file, an outline file with a property other than `ward_id`, `boundary_year` and `area_km2`, more than 4 decimals, a tolerance below 250 m, a missing MDB credit, a ward the site does not list, and every private path or text. The release folder holds no geometry at all: no `.geojson`, `.topojson`, `.pmtiles`, `.shp` or `.fgb` and no coordinate arrays.
8. Decided on 22 December 2026: yes, a fresh reviewer rechecks. The step as written: decide whether a fresh reviewer must recheck the v1.0.0 build before production, or whether the scripted checks in step 7 are enough. R4 left this as his decision.
9. **Ubayd:** production deploy, with the same `web/out` folder that was checked and no rebuild in between.

### Launched on 24 December 2026

The repository is public, the GitHub Release v1.0.0 is published and `web/out` (tree hash `b2a4bf47...`) is in production, deployment `dpl_H3aAKmRJG7iXEBcDYxEKtSJuDJjr`. Every live file matched the reviewed folder by SHA-256 except two: Vercel appends its toolbar loader to one script, and `vercel.json` is not served as is. The Stats SA email was not sent (W8).

### Updating the site without a new data release

If the 2026-ward page is live, use the build and check commands in the next section, or the page disappears. The data release stays v1.0.0, so nothing on GitHub Releases changes. On an up-to-date `main`: `npm run build` in `web/`, then `uv run python scripts/check_launch.py` from the root, then **Ubayd** runs the production command in step 4 below on that same folder. Do not pass the 1.0.0 launch hash to `--expect`: it belongs to the launch build and fails on any new one.

After the deploy, run the live checks in step 5 below, and check that a preload file answers 200:

```powershell
(Invoke-WebRequest -UseBasicParsing https://sa-ward-population.vercel.app/map/__next.map.__PAGE__.txt).StatusCode
```

### Publishing the 2026-ward page (run on 1 January 2027)

Ubayd ran the check and the production deploy on 1 January 2027: deployment `HkncjsgVZMRSjES5SY2CtgVVganj`, `web/out` tree hash `f036950cdf4eb9761a0cb0840fda447efe5cdd078b744c8c3b83f8fbbda97886`. 93 of 95 live files match the reviewed folder by SHA-256. The other two are the ones that differed at the 1.0.0 launch: `vercel.json`, which is not served, and the script Vercel appends its toolbar loader to. The live pages were opened at 375 and 1280 px with no error. The steps below stay for the next update.

Needs Ubayd's own yes (decision W24). First: [PR #120](https://github.com/ubayd-hattas/sa-ward-population/pull/120) is merged, so that the licence file the page names is on `main`. Then Ubayd:

- rereads Stats SA's copyright page (https://www.statssa.gov.za/?page_id=425) and checks that it still allows figures reworked from theirs, with credit;
- confirms decision M31.

Release 1.0.0 on GitHub does not change (decision W25). The page, its four files and the words about it on the Overview, Method, Downloads and About pages exist only in a build with `NEW_WARDS=1`.

1. Build and check in Git Bash, from the repository root, with `data/release/v1.0.0/`, `data/release/new-wards-v0.1.0/` and `data/public-map/` in place. The last line of the check must be `ALL CHECKS PASS`.

   ```
   (cd web && NEW_WARDS=1 npm run build)
   uv run python scripts/check_launch.py --new-wards
   ```

   This starts from an up-to-date `main`. Every rebuild gets a new hash, even with the same content.
2. A fresh reviewer reads that `web/out` and records its tree hash in `docs/review-notes/`. From here to the deploy, never run `npm test` or `npm run build` in that folder: both rewrite `web/out`.
3. **Ubayd:** check that the folder is the one reviewed, with the hash from step 2 and never an older one. Then run the production command in step 4 of the launch commands below, from the same folder.

   ```
   uv run python scripts/check_launch.py --new-wards --expect <hash>
   ```

4. Check the live page: `/new-wards/` and `/data/new-wards/README.txt` answer 200, and one ward opens at phone and desktop width.
5. In a follow-up pull request, change "not published" in `README.md` and in section 10 of `docs/data-card.md`, and add the date here.

To take the page down, build without `NEW_WARDS`, run the check without `--new-wards`, and deploy. Every later build of the site needs `NEW_WARDS=1`, or the page disappears.

### Launch commands for v1.0.0 (Ubayd), already run

First: PR #115 is merged and you are on an up-to-date `main`. Run these in PowerShell from the repository root, in this order. Do not follow the pilot steps higher up in this file: they rebuild `web/out`.

1. Check that `web/out` is still the folder reviewed on 23 December 2026. The last line must be `ALL CHECKS PASS`. If it is not, stop.

```powershell
uv run python scripts/check_launch.py --expect b2a4bf47bb42f2bc456980c5a09491d263035c481b61cccd86e37000b2fb5df5
```

2. Make the repository public. Old commits, pull requests, Actions logs and the author emails in them become public too.

```powershell
gh repo edit ubayd-hattas/sa-ward-population --visibility public --accept-visibility-change-consequences
```

3. Publish the release with its seven files. The text is `docs/release-notes-v1.0.0.md`.

```powershell
gh release create v1.0.0 data/release/v1.0.0/ward_estimates_2022.csv data/release/v1.0.0/ward_estimates_2022.parquet data/release/v1.0.0/municipality_estimates_2022.csv data/release/v1.0.0/municipality_estimates_2022.parquet data/release/v1.0.0/schema.json data/release/v1.0.0/manifest.json data/release/v1.0.0/LICENSE-DATA.md --repo ubayd-hattas/sa-ward-population --target main --title "Release 1.0.0" --notes-file docs/release-notes-v1.0.0.md
```

   Check a download before going on. It must say 200.

```powershell
(Invoke-WebRequest -UseBasicParsing https://github.com/ubayd-hattas/sa-ward-population/releases/download/v1.0.0/manifest.json).StatusCode
```

4. Deploy the same folder to production.

```powershell
vercel deploy web/out --prod --project sa-ward-population --scope ubayd-hattas-projects
```

5. Check the live site. The first command must print nothing. The second must show `nosniff` and no `X-Robots-Tag`.

```powershell
(Invoke-WebRequest -UseBasicParsing https://sa-ward-population.vercel.app/).Content | Select-String noindex
```

```powershell
(Invoke-WebRequest -UseBasicParsing https://sa-ward-population.vercel.app/map/).Headers
```

Never run `npm test` or `npm run build` between the review and the deploy: both rewrite `web/out`.
