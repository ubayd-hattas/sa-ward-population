# Review RP, build session notes (21 November 2026)

Written by the build session before the review, as `docs/review-checklist.md` asks. The reviewer adds a `## Review` section below this one. This session wrote none of the verdict.

Sections to apply: A, B, C (pilot intervals), D, E, F, G and the RP list.

## What was built

Western Cape pilot only: 406 wards in 6 districts, 2020 boundaries, 2022 estimates.

| Piece | Where | PR |
|---|---|---|
| Features table (49 columns, 44 on the allow-list) | `src/wardpop/features/` | #15 |
| Folds and metrics | `src/wardpop/validation/`, `config.py` | #19 |
| Baselines B0, B0b, B1, B2 | `src/wardpop/models/baselines.py` | #20 |
| Pilot LightGBM and shuffled-target check | `src/wardpop/models/gbm.py` | #23 |
| Pilot intervals (M12, M22) | `src/wardpop/models/conformal.py` | #24, real run #25 |
| Copy check and licence lines | `tests/test_copy.py`, `LICENSE-DATA.md` | #26 |
| Pilot export | `src/wardpop/export/pilot.py` | #27, real run #28 |
| Pilot site | `web/` | #29 (open when this was written) |

Pilot results, from `docs/results.md`:

- Model median absolute error 32.0% against 39.5% for B1, the best baseline at ward level.
- Municipal level 14.4% against 23.2% for B0b.
- RMSE of log density 0.611, worse than B1's 0.563. The site says so.
- 90% intervals cover 82.5% of wards, outside the 88 to 92% target (M11). Cape Town covers 46.6%, DC5 60.0%, the other four districts 95.7 to 100%. Median width is 278% of the estimate.

## What the site shows and does not show

- Three pages: results, method and limits, about. Static export, no server.
- It reads only `results.json` and `manifest.json` from the release folder. The ward table sits under `private/` (P7) and no page, script or test reads it. There is no ward lookup and no per-ward scatter (P8). There is no map and no geometry.
- Every page carries the W7 header line, the W4 sentence read from `results.json` and checked against the exact text, `noindex, nofollow`, and "2022" in the title. `robots.txt` disallows everything.
- The coverage miss is stated on the results and method pages.

## What I verified myself (scratch worktree of `feat/pilot-site`, 21 November)

- `npm ci`, `npm run typecheck` and `npm run lint`: no errors.
- `npm test`: 4 test files, 60 tests passed.
- `PILOT_USE_FIXTURE=1 npm run build`: built. The postbuild check printed "out/ holds no private path, ward key, geometry key or extra data file". `out/data` holds `manifest.json` and `results.json` only.
- `uv run pytest tests/test_copy.py` with `web/out` present: 10 passed.
- CI `python` and `web` jobs green on the earlier commits of #29. The jobs on the last commits were still running when I checked.
- Real export (`wardpop export --pilot`) ran clean on the laptop. 406 wards, every interval holds its estimate, no geometry in the public files.
- Reviewer agents, each in a fresh context, looked at #26, #27, #28 and #29. Blockers found: #27 had no `boundary_year` on ward records (fixed before merge). No blockers on the others. Their should-fix items were applied.

## What I did not verify

- The full Python suite on the final head of #29. The builder reported exit 0 and I did not keep a pass count.
- The site in a browser. The builder viewed the real-data build at 1280 px and the top of the results page at 390 px inside an iframe. Nobody has viewed the method or about pages at phone width, and nobody has tested keyboard use by hand. Contrast ratios were computed from the token colours, not measured on screen.
- Whether a Vercel deploy from `web/` ignores files listed in `.gitignore`. The release folder is outside `web/`.
- The Stats SA line in `LICENSE-DATA.md` against Stats SA's copyright page. That check is Ubayd's. I do not know if he has done it.
- Notebook 02 and notebook 03: Ubayd skipped both. `scripts/pilot_eda.py` and `docs/notes/pilot-eda.md` were produced by the build session instead, with no imagery check. The checklist's RP list names notebook 02's observations as an input, so the reviewer will not find them.

## Open questions for the reviewer

1. **Interval coverage (item C).** 82.5% overall is a should-change under checklist C2. Is the wording on the site enough for a quiet pilot, or should the pilot hold until T4.1 replaces these intervals? Cape Town's 116 wards are the cause: its intervals come from the other five districts, whose wards are about four times smaller in people.
2. **Summary metrics have no interval.** The results tables show medians and RMSE without one. The page says so and points to the measured coverage. Rule 9 says every number is shown with its interval. Does a table of summary metrics count?
3. **Public hashes.** The public `manifest.json` lists SHA-256 hashes of the inputs, including `wards_2020.parquet`. They identify a file and carry no geometry. Confirm that is acceptable under L2.
4. **Ward table (O2).** It is not public. If Ubayd later wants a ward lookup behind the Vercel login, that is a new build flag and a new review.
5. **Typed figures.** A few numbers on the pages come from docs, not from `results.json` (Cape Town ward sizes, 97.3%, 119 and 287 wards). The PR body lists each with its source line.
6. **About page.** It has no author name or contact address. Ubayd decides.

## Deploy plan (checklist RP item 5)

Not started. `docs/deploy.md` does not exist. Ubayd runs the Vercel project creation, the deploy and the DNS record himself, and each needs his yes. Vercel's current Hobby terms for a custom domain and for Deployment Protection have not been checked yet. They go in `docs/deploy.md` with links.

## Process notes

- `claude --bg` hung on this machine, so builds ran as subagents in isolated worktrees.
- Two scratch worktrees under `.claude/worktrees/` are still registered.
- Decisions added this stretch: M21, M22, P7, P8.
