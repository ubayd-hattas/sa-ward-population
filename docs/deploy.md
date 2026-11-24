# Deploying the pilot site

Written 21 November 2026 for task T5.2p. The site is a static export, so a deploy is "build `web/out/`, upload that folder". Ubayd runs every step marked **Ubayd** (decision P4). Nothing here has been run yet.

## Where it goes

- Vercel team: `ubayd-hattas-projects`.
- Project: `sa-ward-population`, project ID `prj_km8Bjk4MLPQQNY7zaQ61p2L44Qsm`. Created 21 November 2026 with no Git repository linked, so pushing to GitHub never deploys anything.
- Address: Vercel assigns `<project name>.vercel.app` on the first production deploy, if the name is free. This follows decision W10: no custom domain and no DNS change for the pilot.
- Protection: Vercel Authentication is on for individual deployment URLs and previews. The main `.vercel.app` address stays public. The site stays quiet by other means: `noindex, nofollow` on every page, no posts, no link from SA Data Hub (W5).

**Never deploy `web/out-private/`** (or `web/public-private/`). They belong to the private ward map and hold MDB ward geometry (decisions L2 and P11, `docs/private-map.md`). Only `web/out` is ever uploaded.

## Before the first deploy

1. PR #34 (RP pre-deploy changes) is merged. It changes `robots.txt` so search engines can read the `noindex` tag.
2. `data/release/pilot-0.2.0/` exists on your laptop and is current (`uv run wardpop export --pilot`). The site build reads only `results.json` and `manifest.json` from it. The ward table in `private/` is never read.
3. Your yes to the deploy is written at the bottom of this file, with the date.

## Steps

All commands run from the repository root in a terminal on your laptop.

**1. Build the site from the real release (Ubayd or Claude).**

```
cd web
npm ci
npm run build
```

The prebuild step copies the two public files into `web/public/data/`. The postbuild step checks `web/out/`. It must print `check-out: out/ holds no private path, ward key, geometry key or extra data file`. If it prints anything else, stop.

**2. Log in (Ubayd).** This opens your browser.

```
vercel login
vercel whoami
```

`vercel whoami` should print your account. The CLI version installed is 66.6.0.

**3. Preview first (Ubayd).** A preview is behind Vercel Authentication, so only you can open it.

```
vercel --project sa-ward-population --scope ubayd-hattas-projects web/out
```

The CLI prints a preview URL. Open it while logged in to Vercel and look at all three pages at phone and desktop width. This command is from Vercel's CLI docs (`--project` deploys to a named project without linking the folder). The static-folder case has not been run on this machine. If the CLI asks to set up or link a project, answer that it is an existing project named `sa-ward-population`, with no framework and no build command, and the output folder is the folder itself.

**4. Production (Ubayd, needs your yes).**

```
vercel --prod --project sa-ward-population --scope ubayd-hattas-projects web/out
```

The CLI prints the production URL. The first production deploy assigns `sa-ward-population.vercel.app`.

## Checks after the production deploy

Run these from any terminal. Replace the address with the one the CLI printed.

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
- Whether the first CLI deploy of a plain folder needs any prompts answered, as above.
- The response headers from `out/vercel.json` (decision P10) are unverified until the next deploy. Whether Vercel applies `out/vercel.json` from a plain-folder deploy is unconfirmed. Until then the site relies on the meta tag.
- Hobby plan rules about public sites that show modelled figures. Not looked at.

## Your yes

Ubayd ran the CLI on 21 November 2026 expecting a preview. The CLI made a production deployment instead and aliased `https://sa-ward-population.vercel.app`, because the project had no earlier production deployment. Ubayd accepted the result and keeps it live. Lesson: the first deploy to an empty Vercel project becomes production. Next time, use `--target preview` if a preview is wanted (check the CLI help first).

## Live checks (21 November 2026, after the deploy)

Run with curl against `https://sa-ward-population.vercel.app`:

- `/`, `/method`, `/about`, `/robots.txt` and `/data/results.json` answer 200.
- `/data/ward_estimates.json` and `/private/ward_estimates.json` answer 404.
- The page carries `<meta name="robots" content="noindex, nofollow"/>`. `robots.txt` is `User-agent: *` / `Allow: /`.
- The unique deployment URL answers 302 (Vercel Authentication).
- No `X-Robots-Tag` header at that time, as expected. `out/vercel.json` (P10) was added afterwards and has not been seen live.

Not done: a look at the live pages at phone and desktop width.
