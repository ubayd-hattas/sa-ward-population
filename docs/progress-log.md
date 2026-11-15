# Progress log

One line per finished task: date, task, PR, result.

- 2026-11-15, T0.2 repo skeleton, [PR #2](https://github.com/ubayd-hattas/sa-ward-population/pull/2): merged by Ubayd. uv project, Typer CLI stubs, 11 tests, CI green.
- 2026-11-15, autonomy rules in CLAUDE.md, [PR #3](https://github.com/ubayd-hattas/sa-ward-population/pull/3): merged. Docs only.
- 2026-11-15, T0.6 boundary files (code side), [PR #4](https://github.com/ubayd-hattas/sa-ward-population/pull/4): all three MDB shapefiles match the tables exactly. 2011 file is every ward twice (exact copies). MDB licence gap recorded; T0.7 email draft for Ubayd.
- 2026-11-15, T0.4 close open source rows: WorldPop licence (CC BY 4.0) and SA census input (2022, 213 municipal units), Meta licence, SRTM terms, Vercel rate limiting, GitHub limits closed; IEC ward data not found (site blocked fetch), left UNVERIFIED. All method.md links checked. [PR #5](https://github.com/ubayd-hattas/sa-ward-population/pull/5).
- 2026-11-15, T0.3 `wardpop ee check`, [PR #6](https://github.com/ubayd-hattas/sa-ward-population/pull/6): live check run after Ubayd's sign-in, 10 of 10 ok (all 9 assets exist with the right years; WorldPop ID `R2025A/v1/pop` confirmed). First run found a bug (sum was 0 because the collection's first tile is in Brazil); fixed. Test box sums to about 3,525 raw fractional count.
- 2026-11-15, T1.1a ingest stage (tables), [PR #7](https://github.com/ubayd-hattas/sa-ward-population/pull/7): four interim tables, 40 of 40 checks pass on the real files (manifest totals reproduced, wards sum to all 213 municipal totals within 1.9e-09 people). 117 tests. Stopped at PR for review (Opus task).
- 2026-11-15, T1.1b ingest stage (geometry), [PR #8](https://github.com/ubayd-hattas/sa-ward-population/pull/8): wards_2020/2016/2011 GeoParquet, 75 of 75 checks pass; zero code mismatches in all three vintages; equal-area vs geodesic within 0.0054%; 2011 file's municipality attributes found to be 2016 codes, left empty. 144 tests. Stopped at PR (Opus task).
- 2026-11-15, T1.2 ee upload-wards and ee extract, [PR #9](https://github.com/ubayd-hattas/sa-ward-population/pull/9) (draft): code, 180 tests and an opt-in live reduction test done; live upload blocked because the Earth Engine project has no asset root (docs/ee-setup.md). Needs Ubayd in a browser.
