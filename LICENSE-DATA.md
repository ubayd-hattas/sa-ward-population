# Data licence

This file covers data files published by this project (the release files described in `docs/architecture.md`). The code is under the MIT licence in `LICENSE`.

## What this project produces

The columns this project computes (ward and municipal model estimates, their prediction intervals, settlement type, model version) are licensed under [Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)](https://creativecommons.org/licenses/by-nc/4.0/).

These are independent model estimates. They are not official statistics and are not affiliated with or endorsed by Statistics South Africa.

## What stays under Stats SA's terms

Figures taken or reworked from Statistics South Africa are not ours to license. In the release files these are `reference_population` in the ward file (Stats SA's ward-level figure, rounded to whole people), `difference_pct` in the ward file (computed from that figure), and `reference_population` in the municipal file (the sum of the municipality's ward figures, which equals Stats SA's Census 2022 municipal total, rounded to whole people), and anything else derived directly from them. They stay under Stats SA's terms of use. As found in Stats SA publications, those terms require crediting Stats SA as the source, identifying the result as independent processing by the user, and obtaining prior written permission before selling the data or any reprocessed version of it. Ubayd checked this against the Stats SA copyright page on 21 November 2026 (see the Attribution entry). The page itself carries the first two conditions only; the no-selling condition comes from Stats SA publications.

If those terms turn out to be stricter than expected, the Stats SA-derived columns are dropped from the release files and the docs link to the source instead.

## Attribution

Each input below is credited as the source. Licences and terms are the ones recorded in `docs/data-sources.md` (read 15 November 2026). Nothing here adds terms beyond those.

- **Statistics South Africa.** Ward Level Small Area Population Estimates, 2022. Checked by Ubayd against the Stats SA copyright page (https://www.statssa.gov.za/?page_id=425) on 21 November 2026. The page says users may apply the information as they wish, provided they acknowledge Stats SA as the source of the basic data wherever they process, apply, utilise, publish or distribute it, and specify that the application and analysis result from their own processing of the data. This project does both: Stats SA is named as the source of the ward figures, and every page says the estimates are an independent model and not an official statistic. The page also disclaims liability for the accuracy and currency of its material, and the project makes no claim on Stats SA's behalf. The ban on selling the data or any reprocessed version without Stats SA's prior written permission is not on the copyright page. It comes from Stats SA publications, so it is kept as a condition. Stats SA terms apply to these figures, not CC BY-NC 4.0 (decisions L1 and L7). Rechecked by Ubayd's browser session on 8 December 2026, unchanged.
- **Google Open Buildings.** Open Buildings 2.5D Temporal v1 and Open Buildings V3 polygons, by Google Research. Used under CC BY 4.0 (decision L6): https://creativecommons.org/licenses/by/4.0/
- **VIIRS night-time lights.** VIIRS annual night lights V2.2 (`NOAA/VIIRS/DNB/ANNUAL_V22`), Earth Observation Group, Colorado School of Mines. The Earth Engine catalog describes it as free for public use. No attribution wording has been recorded beyond naming the source.
- **ESA WorldCover.** ESA WorldCover v200 (2021), European Space Agency. Used under CC BY 4.0: https://creativecommons.org/licenses/by/4.0/
- **European Commission JRC GHSL.** Global Human Settlement Layer built-up surface and volume, R2023A, European Commission Joint Research Centre. Reuse is allowed with acknowledgement, so the JRC GHSL is acknowledged as the source.
- **SRTM terrain.** NASA JPL (2013), doi:10.5067/MEASURES/SRTM/SRTMGL1.003. NASA LP DAAC states the dataset is openly shared without restriction.
