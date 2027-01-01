# 2026-ward product: public files and pages

The contract between the pipeline and the website. Method: `new-wards-method.md`. Decisions: M30, W24.

## Files

Two CSV files, a README and one JSON manifest, in `data/release/new-wards-v0.1.0/`. IDs are text. Sorted by code, never by size or difference.

**`new_wards_2022.csv`**, one row per 2026 ward (4,485).

| Column | Type | Meaning |
|---|---|---|
| `ward_id` | text | 8 digits, 2026 code. Never join it to a 2020 code |
| `boundary_year` | 2026 | |
| `ward_number` | integer | Digits 6 to 8 of the code |
| `municipality_code` | text | 2026 municipality, such as `WC024` |
| `municipality_name` | text | As the Municipal Demarcation Board writes it in the 2026 file |
| `province_code` | text | `WC`, `EC`, `NC`, `FS`, `KZN`, `NW`, `GT`, `MP`, `LIM` |
| `carried_2022` | integer | Stats SA's 2022 ward figure carried to this ward |
| `carried_low`, `carried_high` | integer or empty | Range around the carried figure, rounded outward. It covers splitting error, building change and differences in how Stats SA realigned figures, as measured on the 2011 to 2016 redraw |
| `basis` | text | `unchanged`, `moved_whole` or `split` |
| `very_uncertain` | true or false | See the method |
| `model_estimate`, `model_low`, `model_high` | integer or empty | The project's model on this ward, 90% interval |
| `model_note` | text or empty | Why there is no model estimate: `not_run`, `spans_folds`, or `withheld` when a pass mark failed |

Empty rules: `carried_low` and `carried_high` are both empty for `unchanged` and `moved_whole`, and for a figure of 0. The three model columns are empty together, and then `model_note` is filled.

**`new_wards_sources.csv`**, one row per old ward that feeds a new one.

| Column | Type | Meaning |
|---|---|---|
| `ward_id_2026`, `ward_id_2020` | text | |
| `share_of_old_ward` | 0 to 1, 4 decimals | How much of the 2020 ward's figure moved here |
| `people` | integer | That share of its 2022 figure |

Rows that round to 0 people are left out. People are rounded row by row, so a ward's rows can add up to 1 or 2 more or fewer than its figure. A share of 0.0 means under 0.01%.

**`README.txt`**: what the page says beside the figures (what they are, where the range was too narrow in the test, use, terms, credits), for someone who only has the files. The full terms are in `LICENSE-NEW-WARDS.md`.

**`manifest.json`**: `version`, `created_utc`, `rows`, the SHA-256 of each file, `weak_provinces` (a list of province codes) and `weak_province_coverage` (province code to the share of wards inside the range when that province was held out), `small_wards` (`under`, `coverage`, or null) and `readme_sha256`.

## Pages

Behind a build flag, `NEW_WARDS=1`. Without the flag the built site holds no page, link, file or word about this product. It stays off until Ubayd says yes to publishing.

- `/new-wards/`: find a ward by municipality and number. `?ward=<ward_id>` opens it directly, so a link to one ward can be shared. The view prints on one A4 page.
- One ward shows, in this order: the carried figure with its range, what the range means, which 2020 wards it came from, the model estimate with its interval, the notes that apply, the credits.
- A download link for the README and each CSV, with the version and date of the files.
- The Overview, Method, Downloads and About pages mention the product in the same build, and only then (W25).

## Words

`docs/responsible-ai.md` applies. Also:

- The carried figure is called "Stats SA's 2022 figure, carried to the 2026 ward". Never "the population of ward X".
- `unchanged`: "This ward's boundary did not change. This is Stats SA's own 2022 figure."
- `moved_whole`: "almost no splitting". `split`: always shown with its range.
- `very_uncertain`: "The carried figure is very uncertain. This describes wards of this kind. It says nothing about this ward alone."
- `spans_folds`: "No model estimate: this ward spans areas the model was trained on." `not_run`: "No model estimate yet." `withheld`: "No model estimate: it did not pass the checks set for it."
- Beside every figure: "2022 people on 2026 boundaries. Areas that have grown since will be too low."
- Beside the two figures: "A difference shows that two methods disagree. It does not show which is closer. The model was trained on Stats SA figures from other districts, so agreement between the two is not independent confirmation."
- In a weak province, beside the range: "In our test, <share> in 100 wards in <province> fell inside this range. The target is 90, so the range is too narrow here." The share comes from the manifest, never typed into the page.
- A ward with a range, a figure under 5,000 and no weak-province note: "In our test, <share> in 100 wards with a figure under 5 000 fell inside this range. The target is 90, so the range is too narrow here." Both numbers come from the manifest.
- On every ward: "The carried figure starts from Stats SA's figures for the 2020 wards. Where one of those looks too low or too high for the area, the carried figure will too." No ward is singled out for it (W3).
- Use line: "For planning services, read beside official figures. Not for deciding on their own how funds or services are allocated, and not for ward delimitation, election results or claims about a party."
- Credits: Stats SA (Ward Level Small Area Population Estimates, 2022), Municipal Demarcation Board (2026 ward boundaries), Google Open Buildings 2.5D Temporal. Prior work: Daniel de Kadt and Lethokuhle Sikosana, https://ddekadt.com/elections/sa-2026/
- No ranking, no "top" list, no sort by figure or by difference.
