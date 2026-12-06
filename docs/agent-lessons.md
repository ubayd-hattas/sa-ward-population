# Agent lessons

Every worker reads this before planning a task. Each entry is something that went wrong or nearly did, with the task and PR it came from. Add new entries at the bottom: date, task ID, PR number, one to three sentences.

## From merged PR lessons

- **2026-11-21, T5.6, PR #26.** Keep the ban list in one place. The copy test reads the quoted phrases from the wording table in `docs/responsible-ai.md`, so the table and the check cannot drift apart. A check that cannot fail proves nothing, so the scanner has its own test on a temp file with a banned phrase.
- **2026-11-21, T4.4p, PR #27.** Treat a release as a product. Write it only after it passes its own schema, record the hash of every input and output, and refuse stale inputs. Round an interval outward (floor the low end, ceil the high end) so a published range is never narrower than the measured one.
- **2026-11-21, T5.4p, PR #29.** A static site that must never show private data is safest when the private file never enters the build. Checking the output folder afterwards is a second guard, not the first.
- **2026-11-21, RP pre-deploy, PR #34.** A check that guards a public build should name what it refuses by file type, not only by content it expects to find. The old `check-out` scanned text for geometry keys but let a `.geojson` or `.pmtiles` file through unread.
- **2026-11-22, README, PR #37 (open when written).** A README is public copy under decision W9, so every number in it needs a line in `docs/results.md` to point at. Writing the sources list beside the draft caught two claims that could not be sourced.

## From the pilot run (gate findings)

- **2026-11-22, run process.** `claude --bg` hangs on this machine. Run builders as subagents in isolated worktrees instead.
- **2026-11-22, T5.2p deploy.** The first deploy of a plain folder to an empty Vercel project becomes production. If a preview is wanted, use the preview target, and read the CLI help for the flag before running anything.
- **2026-11-22, run process.** A builder's "tests passed" needs a re-run in a scratch worktree, because several reports had no summary line. Pytest here hides the count by default. Run `uv run pytest -p no:warnings -o addopts="" -q` to see it.
- **2026-11-22, T4.4p, PR #27.** Ward records need `boundary_year`. The review on PR #27 found it missing from the export.
- **2026-11-22, RP review item 4.** A `robots.txt` Disallow stops crawlers from reading the `noindex` tag, so the page can still be indexed from links. Allow crawling and rely on `noindex` in the page.
- **2026-11-22, run process.** `git worktree remove` can hang on Windows while a test run still holds `.venv`. Stop the test run first, then remove the worktree.
- **2026-11-23, municipal summary (M23), PR #43.** Small groups identify places. A district row of one municipality names it; dropping small rows still leaves it derivable as the overall count minus the listed rows; and a row where every member misses (or every member is inside) tells you each member's outcome. Before publishing any "summary only" breakdown, check group sizes and subtraction from the total. Here the fix was overall counts only. Examples in docs must not match a real group either: an example sized like one real district, beside a published overall count, can identify it.
- **2026-11-23, run process.** A PR merged while its worker still has review fixes pending loses those fixes: #43 and #45 both merged before their last commits, so main briefly carried per-district municipal rows and lacked the reading-check fixes. Merge only after the worker's final report has arrived and the reviewer has seen the final head. Check `git rev-list --count origin/main..origin/<branch>` is 0 after a merge.
- **2026-11-23, usage limit.** Four Opus agents running at once exhausted the 5-hour usage limit and stopped them together. Keep two agents at a time, and resume stopped agents with SendMessage in a staggered order.
- **2026-11-25, T1.5, PR #53.** A sum of counts is only right on the grid the counts were made on, and Earth Engine resamples without an error. Have each row say which grid it was read on, and carry a second total built from density so a wrong read shows up as two totals that disagree.
- **2026-11-25, T1.5 gate, PR #53.** A check that runs after the export still spends the quota. Check what can be checked (image count, grid) before any task starts.
- **2026-11-25, T1.5 gate, PR #53.** A guard test written for today's code can block the next planned task. Read the next rows in the plan before banning an import across a whole folder.
- **2026-11-25, open after T1.5, PR #53.** Not tested on Earth Engine: the preflight refuses a grid with no CRS code, so the first GHS-POP one-district pilot must show that `grid_info` returns one. If it does not, stop and report.
- **2026-11-25, open before A4, PR #53.** `gbm.py` and `conformal.py` import `models/baselines.py`, and the import guard on `ee/gridded.py` only sees direct imports. The A4 row in `docs/conduct-run.md` puts B3 in `models/baselines.py`, and the guard exempts only that file. The safer layout is a B3 module under `src/wardpop/models/` that the training modules do not import. A4 should use it, move the `MAY_IMPORT_COMPARISONS` exemption to it, and give the reason in its PR.
- **2026-12-05, T2.1b, PR #61.** Earth Engine's `area()` works on a sphere, so it differs from an ellipsoid area by a share that depends on latitude (about +0.02% at 34.5 S, +0.19% at 26 S, +0.26% at 22 S). An area check against a fixed tolerance passed in the Western Cape pilot and failed in Gauteng. Compare against the shared offset of the batch, and test the check at more than one latitude.
- **2026-12-05, run process.** The guard hook reads a combined `git commit && git push` as a push to `main`. Commit first, then push with the branch named: `git push origin <branch>`.
- **2026-12-05, run process.** A session started by another session cannot start a cloud session on its own: the app wants the user's own words. Use a local worktree subagent instead.
- **2026-12-06, T2.1b run process.** A stop mark set for a group of steps must be checked against the group's running total. The runner compared each small-group command with the province's four-group stop figure, so GT and KZN went above their marks without the runner stopping.
