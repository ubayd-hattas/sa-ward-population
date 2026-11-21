# Data licence

This file covers data files published by this project (the release files described in `docs/architecture.md`). The code is under the MIT licence in `LICENSE`.

## What this project produces

The columns this project computes (model estimates, prediction intervals, constrained estimates, settlement type, model version) are licensed under [Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)](https://creativecommons.org/licenses/by-nc/4.0/).

These are independent model estimates. They are not official statistics and are not affiliated with or endorsed by Statistics South Africa.

## What stays under Stats SA's terms

Figures taken or reworked from Statistics South Africa (the reference population per ward, and anything derived directly from it) are not ours to license. They stay under Stats SA's terms of use. As found in Stats SA publications, those terms require crediting Stats SA as the source, identifying the result as independent processing by the user, and obtaining prior written permission before selling the data or any reprocessed version of it. The wording below is Ubayd's reading of the Stats SA copyright page and is still to be checked against it by hand.

If those terms turn out to be stricter than expected, the Stats SA-derived columns are dropped from the release files and the docs link to the source instead.

## Attribution

Each input below is credited as the source. Licences and terms are the ones recorded in `docs/data-sources.md` (read 15 November 2026). Nothing here adds terms beyond those.

- **Statistics South Africa.** To be checked by Ubayd against the Stats SA copyright page (https://www.statssa.gov.za/?page_id=425) before release. Recorded reading, with the source of each clause: Stats SA is acknowledged as the source of the ward-level figures ("Ward Level Small Area Population Estimates, 2022") and the analysis is stated to be this project's own (both from Ubayd's reading of the copyright page, `docs/data-sources.md` line 148); the Stats SA data and any reprocessed version of it may not be sold without Stats SA's prior written permission (from Stats SA publications, not from the copyright page reading). Stats SA terms apply to these figures, not CC BY-NC 4.0 (decisions L1 and L7).
- **Google Open Buildings.** Open Buildings 2.5D Temporal v1 and Open Buildings V3 polygons, by Google Research. Used under CC BY 4.0 (decision L6): https://creativecommons.org/licenses/by/4.0/
- **VIIRS night-time lights.** VIIRS annual night lights V2.2 (`NOAA/VIIRS/DNB/ANNUAL_V22`), Earth Observation Group, Colorado School of Mines. The Earth Engine catalog describes it as free for public use. No attribution wording has been recorded beyond naming the source.
- **ESA WorldCover.** ESA WorldCover v200 (2021), European Space Agency. Used under CC BY 4.0: https://creativecommons.org/licenses/by/4.0/
- **European Commission JRC GHSL.** Global Human Settlement Layer built-up surface and volume, R2023A, European Commission Joint Research Centre. Reuse is allowed with acknowledgement, so the JRC GHSL is acknowledged as the source.
- **SRTM terrain.** NASA JPL (2013), doi:10.5067/MEASURES/SRTM/SRTMGL1.003. NASA LP DAAC states the dataset is openly shared without restriction.
