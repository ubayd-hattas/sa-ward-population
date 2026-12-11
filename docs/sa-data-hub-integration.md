# Linking with SA Data Hub

Written 15 November 2026. Design only. Nothing here is built before week 11.

**Amended at review R1, 16 November 2026:** the Labs subdomain now arrives with the Western Cape pilot site in week 2 (task T5.2p), not in week 11. The pilot is not indexed and SA Data Hub does not link to it until review R4 (decisions W5 and W6 in `docs/decisions.md`). The rest of this design stands.

## Facts this is designed against

The brief describes SA Data Hub as Next.js 14 with PostgreSQL on Neon and a fact and dimension model. The repo's own direction doc (`~/dev/hq/direction/sa-data-hub.md`, 11 November 2026) says otherwise, and I designed against that:

- Production reads JSON files in the repo. The site is statically generated.
- The PostgreSQL migration was paused on 25 October 2026 and the direction doc recommends closing it.
- Next.js 15.5, with an upgrade to 16 in a pull request.
- A build-time check (`assertSiteSourced`) fails the build if a displayed figure lacks a source, release date or checked date.
- 213 municipality pages bring about 80% of traffic. There are no ward pages.
- No automated requests to Stats SA. "No new categories" and maintenance-only are the stated direction for the break.

I did not read the SA Data Hub code this session. File names and types below need checking against the repo in T6b.1.

One more conflict to know about: `~/dev/hq/direction/flagship.md` (10 November) recommends a different flagship project. This brief is a later, explicit choice, so I followed it.

## Options compared

| | 1. Public API | 2. Shared database | 3. Static versioned exports | 4. Monorepo |
|---|---|---|---|---|
| How it works | SA Data Hub calls `/api/v1/` at build or run time and embeds the map | Pipeline writes a fact table into SA Data Hub's Neon database | Pipeline publishes versioned files on GitHub Releases. SA Data Hub copies one version in through a pull request | Both projects in one repo |
| Portfolio value | Good: shows an API with a consumer | Weak: the ML repo looks like a feeder script | Good: standalone repo with a versioned data product that a real site uses | Poor: the ML work is buried in a web repo |
| Coupling and failure | A slow or dead free-tier API breaks SA Data Hub pages or builds | A bad run writes wrong numbers straight into the live database | None at run time. A new version reaches the site only through a reviewed pull request and SA Data Hub's own checks | CI, dependencies and releases of two unrelated stacks tied together |
| Data model fit | Fine | Does not fit: production does not use a database | Fits exactly: the site already reads JSON files from its repo | Not applicable |
| Effort | Medium: client code, error states, caching | High: revive a paused migration | Low: one script and one file | High: restructure a live site's repo |
| Free-tier impact | Adds a run-time dependency on the API host | Neon storage and compute for no reader benefit | None | None |
| Verdict | Later, if a real need appears | Rejected | **Chosen** | Rejected |

## Decided on 15 November 2026 (Ubayd)

- Labs is a separate subdomain, `labs.sadatahub.tech`. No new category inside SA Data Hub during the break.
- **During the break SA Data Hub gets a link to the Labs site and nothing else.** No import script, no `ModelEstimate` type, no block on municipality pages. Stage 1 and the data-model section below stay as the design for later.
- DNS: the domain is on Ubayd's Vercel account, but DNS is hosted at the registrar (orderbox nameservers). So `labs.sadatahub.tech` needs a CNAME record added at the registrar, pointing at the target Vercel shows when the domain is added to the map project. Ubayd adds the record. Both open questions at the end of this file are answered by these decisions.

## Recommendation: static exports now, API link later

**Stage 1 (week 11): static exports.** SA Data Hub gets a small script, `scripts/import-ward-estimates.mjs`, that takes a release version, downloads `municipality_estimates_2022.csv` and `manifest.json` from that GitHub Release, verifies the checksum, and writes one JSON file into the site's data folder. A person runs it and opens a pull request. The build then treats it like any other dataset file.

Why this is safe: a broken pipeline run cannot reach the site, because nothing is fetched at build or run time. A wrong number can only go live if it passes the pipeline's tests, gets published as a release, is imported by hand and passes review.

**Stage 2 (later, not this break: superseded by the "Decided" section above, which allows a link only).** Each municipality page gets a short, clearly separate "Independent model estimate" block and a link to that municipality on the map. The map site links back to the municipality page.

**Stage 3 (only if needed): API.** If SA Data Hub later wants live ward lookup, it calls the public API from the browser with a fallback message. Not planned.

No schedule-based ingestion. A scheduled job that changes live figures without a person looking is the failure this design exists to avoid. A scheduled job that opens an issue saying "version 1.1.0 is available" is fine.

## Data model fit

- **Level:** SA Data Hub has municipality pages, so it ingests municipality aggregates (213 rows). Ward data stay on the map site.
- **Codes:** municipality codes as Stats SA and MDB publish them (`CPT`, `WC011`). T6b.1 checks that SA Data Hub's municipality IDs match, including the 2021 municipal boundaries used by Census 2022.
- **Type:** estimates must not be a `Statistic` in SA Data Hub's sense, because that type means "official figure with a source". Add a separate type, for example `ModelEstimate`, with fields: `value`, `intervalLow`, `intervalHigh`, `modelVersion`, `releaseUrl`, `methodUrl`, `estimateYear`, `boundaryYear`, `kind: "model_estimate"`. The sourcing check gets a matching rule: a model estimate must carry a model version and a method link.
- **Dataset registry and CSV export:** one registry entry titled "Population, independent model estimate (2022)", category "Labs". Its CSV has the interval columns and a `kind` column. It never appears in the same series or file as the census population figure.
- **Update Log:** each imported version gets an entry: "Labs: ward population model v1.0.0 imported", linking to the release notes.

## Where it shows up for users

1. **Municipality pages:** a block under the official population figure, visually distinct, headed "Independent model estimate (Labs)". Content: the estimate with its interval, one sentence saying it is a model output and not an official statistic, a link to the map and the method.
2. **A Labs index page** on SA Data Hub listing model-based projects, each with what it is, its status and its caveats.
3. **Ward lookup and map:** on the map site only. SA Data Hub links to it.

## Brand

| Option | For | Against |
|---|---|---|
| (a) Section of SA Data Hub | One brand, simplest | Puts model output next to official statistics under the same name. That works against the site's main promise that every figure is traced to its source. |
| (b) Sub-brand: SA Data Hub Labs | The label itself says "experimental, estimate". Keeps official and modelled work apart. Room for more projects. | One more name to explain. |
| (c) Own name, "by SA Data Hub" | Maximum independence | Splits attention and search value across two names. A solo builder with five projects does not need a sixth brand. |

**Recommendation: (b), SA Data Hub Labs.** The project is "Ward Population Estimates", a Labs project. The repo keeps its own descriptive name, `sa-ward-population`, which is what a recruiter searches and reads.

## Where it lives

| Option | Search | Deploy independence | Works with a separate repo |
|---|---|---|---|
| Path: `sadatahub.tech/labs/population` | Best: inherits the main domain's standing | Good, if done with a rewrite from the main site to the Labs project's deployment | Yes, with a rewrite rule in SA Data Hub and a `basePath` in the map app |
| Subdomain: `population.sadatahub.tech` | Treated more like a separate site | Best: fully separate | Yes, trivially |
| Separate domain | Starts from zero | Best | Yes, and it costs money |

**Recommendation, staged:**

1. Weeks 9 to 10: deploy the map on its free `*.vercel.app` address. No DNS, no risk to the live site.
2. Week 11: add `labs.sadatahub.tech` as a subdomain pointing at the map project. One DNS record, no change to SA Data Hub's routing. Future Labs projects live at `labs.sadatahub.tech/<project>`.
3. Later, optional: move to `sadatahub.tech/labs/...` through a rewrite if search data show the subdomain is not being found.

I chose the subdomain first because a rewrite makes SA Data Hub's routing depend on another deployment, and the direction doc records that indexing is already that site's biggest problem. Do not add routing risk to it during the break. Whether Vercel's Hobby plan allows the needed domain and rewrite setup is UNVERIFIED and is checked in T6b.2. The map app is built with a configurable base path from day one so either address works.

## Shared look without copy-paste drift

Three levels, cheapest first. Start at level 1.

1. **Tokens file.** One CSS file of custom properties (colours, type scale, spacing, radii) copied from SA Data Hub into `web/src/styles/tokens.css`, with the source commit hash in a comment at the top. A small script compares the two files and fails if they differ. Header and footer are rebuilt in the map app from the tokens: same look, plus a "Labs" marker.
2. **Shared package**, when a second Labs project starts: move tokens, the Tailwind preset, header and footer into a small package installed from GitHub (`npm install github:ubayd-hattas/sadatahub-ui#v1`). No registry needed.
3. **Monorepo of web apps.** Only if there are three or more front ends. Not planned.

## Room to grow

The same pattern serves the fuel price tracker or any later model-based project:

- Its own repo, with a versioned release (`manifest.json`, `schema.json`, a `kind` field).
- Imported into SA Data Hub by the same script pattern, as a `ModelEstimate`.
- Listed on the Labs index page, hosted under `labs.sadatahub.tech/<project>`.

## Decisions that must be made now, in this project

| Decision | Choice |
|---|---|
| Ward ID | The official ward code as a string, with a separate `boundary_year` column. Never an integer, never a made-up ID. |
| Municipality and province codes | Official codes (`CPT`, `WC011`, `WC`). |
| Estimate labelling | Every row and API response carries `kind: "model_estimate"`, `model_version`, and the interval. |
| File schema | As in `architecture.md`, described by `schema.json`, frozen at review R3. |
| Versioning | Semantic. Published versions are immutable. GitHub Releases give permanent URLs. |
| Municipality aggregates | Published by this project, so SA Data Hub never has to sum wards itself. |
| Licence | Code MIT. Outputs CC BY-NC 4.0 with Stats SA and Open Buildings attribution. SA Data Hub's code is MIT. Check that its data pages can carry a CC BY-NC dataset with its own licence line. |
| Base path | The map app reads its base path from config. |
| Design tokens | Copied with a recorded commit hash from day one of the frontend. |

## Open questions for Ubayd (both answered on 15 November 2026, see "Decided" above)

1. Does the Labs idea fit SA Data Hub's "no new categories" rule for the break, or should the municipality-page block wait until term starts and only the cross-link ship in week 11?
2. Who controls DNS for `sadatahub.tech`, and is adding a subdomain free with the current registrar?
