"""Pandera schemas for every table a stage writes.

A schema is checked at the stage boundary, so a wrong join, a lost leading digit or a
duplicated ward fails at once instead of quietly corrupting later stages.
"""

import pandera.polars as pa
import polars as pl

WARD_ID_PATTERN = r"^[1-9]\d{7}$"  # 8 digits; the first is the province (1 to 9)

# The 18 five-year age bands as Stats SA labels them, and the column names used here.
AGE_BAND_LABELS: tuple[str, ...] = (
    "0-4",
    "5-9",
    "10-14",
    "15-19",
    "20-24",
    "25-29",
    "30-34",
    "35-39",
    "40-44",
    "45-49",
    "50-54",
    "55-59",
    "60-64",
    "65-69",
    "70-74",
    "75-79",
    "80-84",
    "85+",
)
AGE_COLUMNS: tuple[str, ...] = tuple(
    "age_85_plus" if label == "85+" else "age_{:02d}_{:02d}".format(*map(int, label.split("-")))
    for label in AGE_BAND_LABELS
)


def _ward_id() -> pa.Column:
    return pa.Column(pl.String, pa.Check.str_matches(WARD_ID_PATTERN), unique=True)


def _boundary_year(year: int) -> pa.Column:
    return pa.Column(pl.Int16, pa.Check.isin([year]))


def _count() -> pa.Column:
    """A weighted count: fractional, never negative, never null."""
    return pa.Column(pl.Float64, pa.Check.ge(0))


WARD_POPULATION_2022 = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2020),
        "population": _count(),
        "male": _count(),
        "female": _count(),
        **{column: _count() for column in AGE_COLUMNS},
    },
    strict=True,
    ordered=True,
    name="ward_population_2022",
)

MUNICIPAL_POPULATION_2022 = pa.DataFrameSchema(
    {
        "muni_code": pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z]+\d*$"), unique=True),
        "muni_name": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "muni_category": pa.Column(pl.String, pa.Check.isin(["metro", "local"])),
        "district_code": pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z]+\d*$")),
        "province_code": pa.Column(pl.String, pa.Check.str_matches(r"^[1-9]$")),
        "ward_prefix": pa.Column(pl.String, pa.Check.str_matches(r"^[1-9]\d{4}$"), unique=True),
        "boundary_year": _boundary_year(2020),
        "population": _count(),
        "male": _count(),
        "female": _count(),
    },
    strict=True,
    ordered=True,
    name="municipal_population_2022",
)

CENSUS2011_ON_2016WARDS = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2016),
        "persons_2011": _count(),
        "household_heads_2011": _count(),
    },
    strict=True,
    ordered=True,
    name="census2011_on_2016wards",
)

CENSUS_1996_2011_ON_2011WARDS = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2011),
        "persons_1996": _count(),
        "persons_2001": _count(),
        "persons_2011": _count(),
        "dwellings_1996": _count(),
        "dwellings_2001": _count(),
        "dwellings_2011": _count(),
    },
    strict=True,
    ordered=True,
    name="census_1996_2011_on_2011wards",
)

PROVINCES: tuple[str, ...] = ("WC", "EC", "NC", "FS", "KZN", "NW", "GT", "MP", "LIM")


def _parent_code(present: bool) -> pa.Column:
    """A municipality or district code, or an all-empty column when the file has none."""
    if present:
        return pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z]+\d*$"))
    return pa.Column(pl.String, pa.Check.isin([]), nullable=True)


# Whether a ward table carries its own municipality and district codes. The 2011 boundary
# file labels its wards with 2016 municipality codes, so the 2011 table leaves both empty.
WARD_PARENT_CODES: dict[int, bool] = {2026: True, 2020: True, 2016: True, 2011: False}


def wards_schema(year: int) -> pa.DataFrameSchema:
    """A ward boundary table as stored: attributes plus geometry as WKB in EPSG:4326."""
    parent_codes = WARD_PARENT_CODES[year]
    return pa.DataFrameSchema(
        {
            "ward_id": _ward_id(),
            "boundary_year": _boundary_year(year),
            "ward_no": pa.Column(pl.Int16, pa.Check.in_range(1, 999)),
            "muni_code": _parent_code(parent_codes),
            "district_code": _parent_code(parent_codes),
            "province_code": pa.Column(pl.String, pa.Check.str_matches(r"^[1-9]$")),
            "province": pa.Column(pl.String, pa.Check.isin(list(PROVINCES))),
            "area_km2": pa.Column(pl.Float64, pa.Check.gt(0)),
            "geometry": pa.Column(pl.Binary),
        },
        strict=True,
        ordered=True,
        name=f"wards_{year}",
    )


def _measure(nullable: bool = False) -> pa.Column:
    return pa.Column(pl.Float64, pa.Check.ge(0), nullable=nullable)


# Building-level features per 2020 ward from the Open Buildings temporal layer (method
# version 3). The mean height is empty where a ward has no built area; the 90th percentile is
# also empty when no 8 m pixel of the ward is at least half built.
BUILDINGS = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2020),
        "imagery_year": pa.Column(pl.Int16, pa.Check.in_range(2016, 2023)),
        "building_count": _measure(),
        "built_area_m2": _measure(),
        "building_volume_m3": _measure(),
        "building_volume_built_m3": _measure(),
        "presence_area_m2": _measure(),
        "valid_area_m2": pa.Column(pl.Float64, pa.Check.gt(0)),
        "height_mean_m": _measure(nullable=True),
        "height_p90_m": _measure(nullable=True),
        "coverage": pa.Column(pl.Float64, pa.Check.in_range(0.98, 1.02)),
    },
    strict=True,
    ordered=True,
    name="buildings",
)


def _fold(n_folds: int, nullable: bool = False) -> pa.Column:
    return pa.Column(pl.Int8, pa.Check.in_range(0, n_folds - 1), nullable=nullable)


# Cross-validation folds (task T2.2, decisions M3 and M13). One row per 2020 ward.
FOLDS = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2020),
        "district_code": _parent_code(True),
        "province_code": pa.Column(pl.String, pa.Check.str_matches(r"^[1-9]$")),
        "district_5fold": _fold(5),
        "province_lopo": _fold(9),
        "random_5fold": _fold(5),
        "pilot_wc": _fold(6, nullable=True),
    },
    strict=True,
    ordered=True,
    name="folds",
)


# Out-of-fold baseline predictions (task T2.3). One row per ward and baseline.
BASELINE_PREDICTIONS = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(WARD_ID_PATTERN)),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(
            pl.String,
            pa.Check.isin(["district_5fold", "province_lopo", "random_5fold", "pilot_wc"]),
        ),
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "baseline": pa.Column(
            pl.String, pa.Check.isin(["B0", "B0b", "B1", "B2_volume", "B2_volume_built"])
        ),
        "predicted": pa.Column(pl.Float64, pa.Check.ge(0)),
    },
    strict=True,
    ordered=True,
    unique=["ward_id", "baseline"],
    name="baseline_predictions",
)


# Out-of-fold model predictions (task T3.0). One row per ward.
MODEL_PREDICTIONS = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(
            pl.String,
            pa.Check.isin(["district_5fold", "province_lopo", "random_5fold", "pilot_wc"]),
        ),
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "model": pa.Column(pl.String, pa.Check.isin(["LightGBM"])),
        "predicted": pa.Column(pl.Float64, pa.Check.gt(0)),
    },
    strict=True,
    ordered=True,
    name="model_predictions",
)


def _row_check(expression: pl.Expr, error: str) -> pa.Check:
    """A check across columns of the same row."""
    return pa.Check(lambda data: data.lazyframe.select(expression), error=error)


# Pilot prediction intervals (task T4.0, decision M12). One row per Western Cape ward: the
# T3.0 estimate, its fold, the fold's width in log space and the interval it gives.
MODEL_INTERVALS = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(["pilot_wc"])),
        "fold": _fold(6),
        "model": pa.Column(pl.String, pa.Check.isin(["LightGBM"])),
        "level": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.lt(1)]),
        "predicted": pa.Column(pl.Float64, pa.Check.gt(0)),
        "width_log": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "interval_low": pa.Column(pl.Float64, pa.Check.gt(0)),
        "interval_high": pa.Column(pl.Float64, pa.Check.lt(float("inf"))),
    },
    checks=[
        _row_check(pl.col("interval_low") <= pl.col("predicted"), "low is at most the estimate"),
        _row_check(pl.col("predicted") <= pl.col("interval_high"), "the estimate is at most high"),
    ],
    strict=True,
    ordered=True,
    name="model_intervals",
)


# The national model's nested search (task T3.2, decision M24). One row per outer fold and
# setting: the setting's values, how many inner folds and outer training wards scored it, its
# inner score, and whether it won that fold. Exactly one winner per fold, with the lowest score.
NATIONAL_SEARCH = pa.DataFrameSchema(
    {
        "scheme": pa.Column(
            pl.String, pa.Check.isin(["district_5fold", "province_lopo", "random_5fold"])
        ),
        "outer_fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "candidate": pa.Column(pl.Int64, pa.Check.ge(0)),
        "max_depth": pa.Column(pl.Int64, pa.Check.ge(1)),
        "num_leaves": pa.Column(pl.Int64, pa.Check.ge(2)),
        "min_data_in_leaf": pa.Column(pl.Int64, pa.Check.ge(1)),
        "learning_rate": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.le(1)]),
        "rounds": pa.Column(pl.Int64, pa.Check.ge(1)),
        "feature_fraction": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.le(1)]),
        "bagging_fraction": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.le(1)]),
        "lambda_l2": pa.Column(pl.Float64, pa.Check.ge(0)),
        "inner_folds": pa.Column(pl.Int8, pa.Check.ge(2)),
        "inner_wards": pa.Column(pl.Int64, pa.Check.ge(1)),
        "score": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "selected": pa.Column(pl.Boolean),
    },
    checks=[
        _row_check(
            pl.col("selected").cast(pl.Int64).sum().over("outer_fold") == 1,
            "exactly one setting wins each outer fold",
        ),
        _row_check(
            ~pl.col("selected") | (pl.col("score") == pl.col("score").min().over("outer_fold")),
            "the winner has its fold's lowest inner score",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["outer_fold", "candidate"],
    name="national_search",
)


# Settlement types (task T3.5, decision M25), the same list as `evaluate.typology`. One row per
# 2020 ward.
SETTLEMENT_TYPE_NAMES: tuple[str, ...] = (
    "dense_small_structure",
    "suburban",
    "high_rise_apartment",
    "small_town",
    "rural_village",
    "farmland",
    "sparse",
)
SETTLEMENT_TYPES = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2020),
        "settlement_type": pa.Column(pl.String, pa.Check.isin(list(SETTLEMENT_TYPE_NAMES))),
    },
    strict=True,
    ordered=True,
    name="settlement_types",
)

# Per-ward log errors of the national model (task T3.5). Private: the data behind the residual
# map and Moran's I. It stays in data/processed and is never published (O2, L2).
WARD_RESIDUALS = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(["district_5fold"])),
        "fold": _fold(5),
        "province_code": pa.Column(pl.String, pa.Check.str_matches(r"^[1-9]$")),
        "settlement_type": pa.Column(pl.String, pa.Check.isin(list(SETTLEMENT_TYPE_NAMES))),
        "log_error": pa.Column(pl.Float64, [pa.Check.gt(float("-inf")), pa.Check.lt(float("inf"))]),
    },
    strict=True,
    ordered=True,
    name="ward_residuals",
)

# Point errors of the national model per held-out province, leave one province out, beside the
# same province's error on district folds (G10a, R2 item 1). Written into docs/results.md by
# `evaluate.province_lopo`. One row per province, in province code order (W3).
PROVINCE_LOPO_ERRORS = pa.DataFrameSchema(
    {
        "province_code": pa.Column(pl.String, pa.Check.str_length(min_value=1), unique=True),
        "province": pa.Column(pl.String, pa.Check.str_length(min_value=1), unique=True),
        "wards": pa.Column(pl.Int64, pa.Check.ge(1)),
        "median_abs_pct_error": pa.Column(pl.Float64, pa.Check.in_range(0, float("inf"))),
        "mean_signed_log_error": pa.Column(
            pl.Float64, [pa.Check.gt(float("-inf")), pa.Check.lt(float("inf"))]
        ),
        "municipalities": pa.Column(pl.Int64, pa.Check.ge(1)),
        "median_abs_municipal_error": pa.Column(pl.Float64, pa.Check.in_range(0, float("inf"))),
        "district_median_abs_pct_error": pa.Column(pl.Float64, pa.Check.in_range(0, float("inf"))),
    },
    strict=True,
    ordered=True,
    name="province_lopo_errors",
)

# Ward metrics of the national model per group (task T3.5). `grouping` is the settlement type,
# the province, or the settlement type as published (types under the minimum pooled, M25).
ERROR_GROUPS = pa.DataFrameSchema(
    {
        "scheme": pa.Column(pl.String, pa.Check.isin(["district_5fold"])),
        "grouping": pa.Column(
            pl.String, pa.Check.isin(["settlement_type", "province", "settlement_type_public"])
        ),
        "group": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "wards": pa.Column(pl.Int64, pa.Check.ge(1)),
        "median_abs_pct_error": pa.Column(pl.Float64, pa.Check.ge(0)),
        "rmse_log_density": pa.Column(pl.Float64, pa.Check.ge(0)),
        "mean_signed_log_error": pa.Column(
            pl.Float64, [pa.Check.gt(float("-inf")), pa.Check.lt(float("inf"))]
        ),
        "within_10pct": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "within_25pct": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "within_50pct": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "municipalities": pa.Column(pl.Int64, pa.Check.ge(1), nullable=True),
        "median_abs_municipal_error": pa.Column(pl.Float64, pa.Check.ge(0), nullable=True),
    },
    checks=[
        _row_check(
            ((pl.col("grouping") == "province") == pl.col("municipalities").is_not_null())
            & (
                pl.col("municipalities").is_not_null()
                == pl.col("median_abs_municipal_error").is_not_null()
            ),
            "municipal columns are filled for provinces only",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["grouping", "group"],
    name="error_groups",
)


# The calibration scores behind the pilot widths (task T4.0). One row per ward and covered
# fold: the ward's own fold, the fold whose width it helps set, the inner model's prediction
# and the score |ln(actual) - ln(predicted)|. A ward never calibrates its own fold.
CALIBRATION_SCORES = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(WARD_ID_PATTERN)),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(["pilot_wc"])),
        "fold": _fold(6),
        "calibrates_fold": _fold(6),
        "predicted": pa.Column(pl.Float64, pa.Check.gt(0)),
        "score": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
    },
    checks=[
        _row_check(
            pl.col("fold") != pl.col("calibrates_fold"), "a ward never calibrates its own fold"
        ),
    ],
    strict=True,
    ordered=True,
    unique=["ward_id", "calibrates_fold"],
    name="calibration_scores",
)


# National prediction intervals (task T4.1, decision M28) ------------------------------------

_INTERVAL_SCHEMES = ["district_5fold", "province_lopo"]
_INTERVAL_LEVELS = [0.5, 0.8, 0.9]


def _finite(nullable: bool = False) -> pa.Column:
    """A float of any sign that is never NaN or infinite."""
    checks = [pa.Check.gt(float("-inf")), pa.Check.lt(float("inf"))]
    return pa.Column(pl.Float64, checks, nullable=nullable)


# One row per ward and level: the T3.2 estimate, the sorted quantile band of the outer fold's
# models in log density, the fold's adjustment for that level and the interval in people.
# `collapsed`: a negative adjustment emptied the band, so both ends start at its midpoint.
# `widened`: an end was moved out to the estimate. Neither ever narrows an interval.
NATIONAL_INTERVALS = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(WARD_ID_PATTERN)),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(_INTERVAL_SCHEMES)),
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "model": pa.Column(pl.String, pa.Check.isin(["LightGBM"])),
        "level": pa.Column(pl.Float64, pa.Check.isin(_INTERVAL_LEVELS)),
        "predicted": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.lt(float("inf"))]),
        "band_low_log_density": _finite(),
        "band_high_log_density": _finite(),
        "adjustment_log": _finite(),
        "interval_low": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.lt(float("inf"))]),
        "interval_high": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.lt(float("inf"))]),
        "collapsed": pa.Column(pl.Boolean),
        "widened": pa.Column(pl.Boolean),
    },
    checks=[
        _row_check(
            pl.col("band_low_log_density") <= pl.col("band_high_log_density"),
            "the band is sorted",
        ),
        _row_check(pl.col("interval_low") <= pl.col("predicted"), "low is at most the estimate"),
        _row_check(pl.col("predicted") <= pl.col("interval_high"), "the estimate is at most high"),
        _row_check(
            pl.col("adjustment_log").n_unique().over("fold", "level") == 1,
            "one adjustment per fold and level",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["ward_id", "level"],
    name="national_intervals",
)

# The width tail of the national 90% intervals, written into docs/results.md (G8a). One row.
NATIONAL_WIDTH_TAIL = pa.DataFrameSchema(
    {
        "wards": pa.Column(pl.Int64, pa.Check.gt(0)),
        "median_pct": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "p90_pct": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "p99_pct": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "max_pct": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
    },
    checks=[
        _row_check(
            (pl.col("median_pct") <= pl.col("p90_pct"))
            & (pl.col("p90_pct") <= pl.col("p99_pct"))
            & (pl.col("p99_pct") <= pl.col("max_pct")),
            "median, 90th, 99th percentile and maximum are in order",
        ),
    ],
    strict=True,
    ordered=True,
    name="national_width_tail",
)

# The calibration scores behind the national adjustments. One row per ward, covered fold and
# level: the ward's own fold, the fold it helps calibrate, the inner models' sorted band, the
# ward's log density and the score max(low - actual, actual - high), negative inside the band.
NATIONAL_CALIBRATION = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(WARD_ID_PATTERN)),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(_INTERVAL_SCHEMES)),
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "calibrates_fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "level": pa.Column(pl.Float64, pa.Check.isin(_INTERVAL_LEVELS)),
        "band_low_log_density": _finite(),
        "band_high_log_density": _finite(),
        "actual_log_density": _finite(),
        "score": _finite(),
    },
    checks=[
        _row_check(
            pl.col("fold") != pl.col("calibrates_fold"), "a ward never calibrates its own fold"
        ),
        _row_check(
            pl.col("band_low_log_density") <= pl.col("band_high_log_density"),
            "the band is sorted",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["ward_id", "calibrates_fold", "level"],
    name="national_calibration",
)

# Coverage of the national intervals per grouping, group and level. `fold` rows also carry the
# fold's calibration count and adjustment. `coverage_before_widening` is the share inside the
# adjusted band alone, before the midpoint and the move to the estimate; it changes no interval.
# `median_width_pct` is a fraction of the estimate, as in the pilot file. Private file:
# `docs/results.md` shows the breakdowns only when every group is large enough; otherwise the
# run stops (decision M25).
INTERVAL_GROUPINGS = (
    "all",
    "outside_western_cape",
    "fold",
    "province",
    "settlement_type",
    "settlement_type_public",
)
NATIONAL_COVERAGE = pa.DataFrameSchema(
    {
        "scheme": pa.Column(pl.String, pa.Check.isin(_INTERVAL_SCHEMES)),
        "grouping": pa.Column(pl.String, pa.Check.isin(list(INTERVAL_GROUPINGS))),
        "group": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "level": pa.Column(pl.Float64, pa.Check.isin(_INTERVAL_LEVELS)),
        "wards": pa.Column(pl.Int64, pa.Check.ge(1)),
        "covered": pa.Column(pl.Int64, pa.Check.ge(0)),
        "below": pa.Column(pl.Int64, pa.Check.ge(0)),
        "above": pa.Column(pl.Int64, pa.Check.ge(0)),
        "coverage": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "coverage_before_widening": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "median_width_pct": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "calibration_wards": pa.Column(pl.Int64, pa.Check.ge(1), nullable=True),
        "adjustment_log": _finite(nullable=True),
    },
    checks=[
        _row_check(
            pl.col("covered") + pl.col("below") + pl.col("above") == pl.col("wards"),
            "covered, below and above add up to the wards",
        ),
        _row_check(
            pl.col("coverage_before_widening") <= pl.col("coverage"),
            "widening never lowers coverage",
        ),
        _row_check(
            (pl.col("grouping") == "fold") == pl.col("calibration_wards").is_not_null(),
            "calibration counts are filled for folds only",
        ),
        _row_check(
            (pl.col("grouping") == "fold") == pl.col("adjustment_log").is_not_null(),
            "adjustments are filled for folds only",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["grouping", "group", "level"],
    name="national_coverage",
)


# Pilot municipal intervals (decision M23). One row per Western Cape municipality: the summed
# out-of-fold ward estimates, the district's municipal width and the rounded interval, beside
# Stats SA's summed ward figures. Stays in data/processed. The pilot publishes no municipal
# row (decision W11); W13 opens municipal rows for the national release only.
MUNICIPAL_INTERVALS = pa.DataFrameSchema(
    {
        "muni_code": pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z]+\d*$"), unique=True),
        "district_code": pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z]+\d*$")),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(["pilot_wc"])),
        "fold": _fold(6),
        "wards": pa.Column(pl.Int64, pa.Check.ge(2)),
        "level": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.lt(1)]),
        "predicted": pa.Column(pl.Float64, pa.Check.gt(0)),
        "width_log": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "interval_low": pa.Column(pl.Int64, pa.Check.ge(0)),
        "estimate": pa.Column(pl.Int64, pa.Check.ge(0)),
        "interval_high": pa.Column(pl.Int64, pa.Check.ge(0)),
        "statssa_total": pa.Column(pl.Float64, pa.Check.gt(0)),
    },
    checks=[
        _row_check(pl.col("interval_low") <= pl.col("estimate"), "low is at most the estimate"),
        _row_check(pl.col("estimate") <= pl.col("interval_high"), "the estimate is at most high"),
    ],
    strict=True,
    ordered=True,
    name="municipal_intervals",
)


# The published municipal summary (decisions M23, W11). One row per held-out district and a
# last row, district "All". Counts only: no municipality code, name, estimate or interval.
MUNICIPAL_SUMMARY = pa.DataFrameSchema(
    {
        "district_code": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "fold": _fold(6, nullable=True),
        "municipalities": pa.Column(pl.Int64, pa.Check.ge(1)),
        "calibration_municipalities": pa.Column(pl.Int64, pa.Check.ge(1), nullable=True),
        "inside": pa.Column(pl.Int64, pa.Check.ge(0)),
        "below": pa.Column(pl.Int64, pa.Check.ge(0)),
        "above": pa.Column(pl.Int64, pa.Check.ge(0)),
        "coverage": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "median_width_pct": pa.Column(pl.Float64, pa.Check.ge(0)),
    },
    checks=[
        _row_check(
            pl.col("inside") + pl.col("below") + pl.col("above") == pl.col("municipalities"),
            "inside, below and above add up to the municipalities",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["district_code"],
    name="municipal_summary",
)


# National municipal intervals and the constrained variant (task T4.3, decisions M16, M29) ---

_MUNI_CODE = r"^[A-Z]+\d*$"

# One row per municipality: the summed out-of-fold ward estimates, its fold's width and the
# rounded interval, beside Stats SA's summed ward figures. This file stays in data/processed.
# The release publishes its district_5fold estimates and intervals, with Stats SA's figure, in
# municipality_estimates_2022 (decisions W13, P22). The province_lopo rows are not published.
NATIONAL_MUNICIPAL_INTERVALS = pa.DataFrameSchema(
    {
        "muni_code": pa.Column(pl.String, pa.Check.str_matches(_MUNI_CODE), unique=True),
        "district_code": pa.Column(pl.String, pa.Check.str_matches(_MUNI_CODE)),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(_INTERVAL_SCHEMES)),
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "wards": pa.Column(pl.Int64, pa.Check.ge(2)),
        "level": pa.Column(pl.Float64, pa.Check.isin([0.9])),
        "predicted": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.lt(float("inf"))]),
        "width_log": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "interval_low": pa.Column(pl.Int64, pa.Check.ge(0)),
        "estimate": pa.Column(pl.Int64, pa.Check.ge(0)),
        "interval_high": pa.Column(pl.Int64, pa.Check.ge(0)),
        "statssa_total": pa.Column(pl.Float64, pa.Check.gt(0)),
    },
    checks=[
        _row_check(pl.col("interval_low") <= pl.col("estimate"), "low is at most the estimate"),
        _row_check(pl.col("estimate") <= pl.col("interval_high"), "the estimate is at most high"),
        _row_check(pl.col("width_log").n_unique().over("fold") == 1, "one width per fold"),
    ],
    strict=True,
    ordered=True,
    name="national_municipal_intervals",
)

# The inner predictions behind the municipal widths: one row per ward and covered fold, from a
# model trained on neither the covered fold nor the ward's own fold.
NATIONAL_MUNICIPAL_CALIBRATION = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(WARD_ID_PATTERN)),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(_INTERVAL_SCHEMES)),
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "calibrates_fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "predicted": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.lt(float("inf"))]),
    },
    checks=[
        _row_check(
            pl.col("fold") != pl.col("calibrates_fold"), "a ward never calibrates its own fold"
        ),
    ],
    strict=True,
    ordered=True,
    unique=["ward_id", "calibrates_fold"],
    name="national_municipal_calibration",
)

# One score per municipality and covered fold: |ln(actual_M) - ln(pred_M)|.
NATIONAL_MUNICIPAL_SCORES = pa.DataFrameSchema(
    {
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(_INTERVAL_SCHEMES)),
        "calibrates_fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "muni_code": pa.Column(pl.String, pa.Check.str_matches(_MUNI_CODE)),
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "score": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
    },
    checks=[
        _row_check(
            pl.col("fold") != pl.col("calibrates_fold"),
            "a municipality never calibrates its own fold",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["calibrates_fold", "muni_code"],
    name="national_municipal_scores",
)

# Counts per outer fold, then one row over all municipalities (fold empty). The fold rows stay
# in the private meta file; results.md shows the overall row only (W11).
NATIONAL_MUNICIPAL_SUMMARY = pa.DataFrameSchema(
    {
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8), nullable=True),
        "municipalities": pa.Column(pl.Int64, pa.Check.ge(1)),
        "calibration_municipalities": pa.Column(pl.Int64, pa.Check.ge(1), nullable=True),
        "width_log": pa.Column(pl.Float64, pa.Check.ge(0), nullable=True),
        "inside": pa.Column(pl.Int64, pa.Check.ge(0)),
        "below": pa.Column(pl.Int64, pa.Check.ge(0)),
        "above": pa.Column(pl.Int64, pa.Check.ge(0)),
        "coverage": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "median_width_pct": pa.Column(pl.Float64, pa.Check.ge(0)),
    },
    checks=[
        _row_check(
            pl.col("inside") + pl.col("below") + pl.col("above") == pl.col("municipalities"),
            "inside, below and above add up to the municipalities",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["fold"],
    name="national_municipal_summary",
)

# The constrained variant (M16): one row per ward of the published scheme. `predicted` is the
# out-of-fold model estimate, unchanged. `estimate_constrained_unrounded` adds up to the census
# total per municipality; `estimate_constrained`, in whole people, to that total rounded half
# up, exactly. A derived output column, never a model input (rule 6).
NATIONAL_CONSTRAINED = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(["district_5fold"])),
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 4)),
        "muni_code": pa.Column(pl.String, pa.Check.str_matches(_MUNI_CODE)),
        "predicted": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.lt(float("inf"))]),
        "census_total": _count(),
        "scale": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "estimate_constrained_unrounded": _count(),
        "estimate_constrained": pa.Column(pl.Int64, pa.Check.ge(0)),
    },
    checks=[
        _row_check(pl.col("scale").n_unique().over("muni_code") == 1, "one scale per municipality"),
    ],
    strict=True,
    ordered=True,
    name="national_constrained",
)


# Ablations of the national model (task T3.3, decision M26) ---------------------------------

ABLATION_NAME_PATTERN = r"^(full|intensive_only|without_[a-z_]+)$"
_FINITE = [pa.Check.gt(float("-inf")), pa.Check.lt(float("inf"))]


def _ablation_name(allow_full: bool) -> pa.Column:
    pattern = ABLATION_NAME_PATTERN if allow_full else r"^(intensive_only|without_[a-z_]+)$"
    return pa.Column(pl.String, pa.Check.str_matches(pattern))


# Out-of-fold predictions of each ablation row. One row per ablation and ward. The full model's
# predictions are the stored T3.2 file and are not repeated here.
ABLATION_PREDICTIONS = pa.DataFrameSchema(
    {
        "ablation": _ablation_name(allow_full=False),
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(WARD_ID_PATTERN)),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(["district_5fold"])),
        "fold": _fold(5),
        "candidate": pa.Column(pl.Int64, pa.Check.ge(0)),
        "predicted": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.lt(float("inf"))]),
    },
    checks=[
        _row_check(
            pl.col("candidate").n_unique().over("ablation", "fold") == 1,
            "one setting per ablation and outer fold",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["ablation", "ward_id"],
    name="ablation_predictions",
)

# The nested search of each ablation row: inner score per outer fold and setting.
ABLATION_SEARCH = pa.DataFrameSchema(
    {
        "scheme": pa.Column(pl.String, pa.Check.isin(["district_5fold"])),
        "ablation": _ablation_name(allow_full=False),
        "outer_fold": _fold(5),
        "candidate": pa.Column(pl.Int64, pa.Check.ge(0)),
        "score": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "selected": pa.Column(pl.Boolean),
    },
    checks=[
        _row_check(
            pl.col("selected").cast(pl.Int64).sum().over("ablation", "outer_fold") == 1,
            "exactly one setting wins each ablation's outer fold",
        ),
        _row_check(
            ~pl.col("selected")
            | (pl.col("score") == pl.col("score").min().over("ablation", "outer_fold")),
            "the winner has its fold's lowest inner score",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["ablation", "outer_fold", "candidate"],
    name="ablation_search",
)

# Metrics per ablation row and the change against the full model on the same wards. `scope` is
# all wards or the wards outside the Western Cape (M15). `removed_groups` is empty for the full
# model and for the intensive-only row, which removes features across groups (F8).
ABLATION_RESULTS = pa.DataFrameSchema(
    {
        "scope": pa.Column(pl.String, pa.Check.isin(["all", "outside_western_cape"])),
        "ablation": _ablation_name(allow_full=True),
        "removed_groups": pa.Column(pl.String),
        "features": pa.Column(pl.Int64, pa.Check.ge(1)),
        "wards": pa.Column(pl.Int64, pa.Check.ge(1)),
        "median_abs_pct_error": pa.Column(pl.Float64, pa.Check.ge(0)),
        "mean_abs_log_error": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
        "rmse_log_density": pa.Column(pl.Float64, pa.Check.ge(0)),
        "mean_signed_log_error": pa.Column(pl.Float64, _FINITE),
        "within_10pct": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "within_25pct": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "within_50pct": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "municipalities": pa.Column(pl.Int64, pa.Check.ge(1)),
        "median_abs_municipal_error": pa.Column(pl.Float64, pa.Check.ge(0)),
        "change_median_abs_pct_error": pa.Column(pl.Float64, _FINITE),
        "change_mean_abs_log_error": pa.Column(pl.Float64, _FINITE),
        "change_rmse_log_density": pa.Column(pl.Float64, _FINITE),
        "change_median_abs_municipal_error": pa.Column(pl.Float64, _FINITE),
    },
    checks=[
        _row_check(
            (pl.col("ablation") == "full").cast(pl.Int64).sum().over("scope") == 1,
            "each scope has one full-model row",
        ),
        _row_check(
            pl.col("wards").n_unique().over("scope") == 1,
            "every row of a scope is scored on the same wards",
        ),
        _row_check(
            (pl.col("ablation") != "full")
            | (
                (pl.col("change_median_abs_pct_error") == 0)
                & (pl.col("change_mean_abs_log_error") == 0)
                & (pl.col("change_rmse_log_density") == 0)
                & (pl.col("change_median_abs_municipal_error") == 0)
            ),
            "the full model's change against itself is 0",
        ),
        _row_check(
            (pl.col("ablation") == "full") | (pl.col("features") < pl.col("features").max()),
            "every ablation row has fewer features than the full model",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["scope", "ablation"],
    name="ablation_results",
)


# Feature contributions (SHAP) of the national model (task T3.3) ----------------------------
# Every value is in log density, the model's raw output. Private: per-ward rows stay in
# data/processed and are never published (O2, P8). Only the summary reaches results.md.

FEATURE_NAME_PATTERN = r"^[a-z][a-z0-9_]*$"

# One row per explained ward: the base value of its fold's model, the sum of its feature
# contributions, and the model's raw output. base + sum = raw.
WARD_CONTRIBUTIONS = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(["district_5fold"])),
        "fold": _fold(5),
        "base_value": pa.Column(pl.Float64, _FINITE),
        "contribution_sum": pa.Column(pl.Float64, _FINITE),
        "raw_prediction": pa.Column(pl.Float64, _FINITE),
        "predicted": pa.Column(pl.Float64, [pa.Check.gt(0), pa.Check.lt(float("inf"))]),
    },
    checks=[
        _row_check(
            (pl.col("base_value") + pl.col("contribution_sum") - pl.col("raw_prediction")).abs()
            <= 1e-9,
            "base value plus contributions equals the raw prediction",
        ),
        _row_check(
            pl.col("base_value").n_unique().over("fold") == 1,
            "one base value per fold model",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["ward_id"],
    name="ward_contributions",
)

# One row per explained ward and feature: the feature's value and its contribution.
FEATURE_CONTRIBUTIONS = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(WARD_ID_PATTERN)),
        "boundary_year": _boundary_year(2020),
        "scheme": pa.Column(pl.String, pa.Check.isin(["district_5fold"])),
        "fold": _fold(5),
        "feature": pa.Column(pl.String, pa.Check.str_matches(FEATURE_NAME_PATTERN)),
        "group": pa.Column(pl.String, pa.Check.str_matches(FEATURE_NAME_PATTERN)),
        "value": pa.Column(pl.Float64, nullable=True),
        "contribution": pa.Column(pl.Float64, _FINITE),
    },
    checks=[
        _row_check(
            pl.col("fold").n_unique().over("ward_id") == 1,
            "all of a ward's contributions come from one fold model",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["ward_id", "feature"],
    name="feature_contributions",
)

# The data for the two figures. `level` is `feature` (mean absolute contribution per feature),
# `group` (mean absolute value of a ward's summed group contribution) or `group_by_fold` (the
# same per outer fold, to show whether the five fold models agree).
CONTRIBUTION_SUMMARY = pa.DataFrameSchema(
    {
        "level": pa.Column(pl.String, pa.Check.isin(["feature", "group", "group_by_fold"])),
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 4), nullable=True),
        "group": pa.Column(pl.String, pa.Check.str_matches(FEATURE_NAME_PATTERN)),
        "feature": pa.Column(pl.String, pa.Check.str_matches(FEATURE_NAME_PATTERN), nullable=True),
        "wards": pa.Column(pl.Int64, pa.Check.ge(1)),
        "mean_abs_contribution": pa.Column(pl.Float64, [pa.Check.ge(0), pa.Check.lt(float("inf"))]),
    },
    checks=[
        _row_check(
            (pl.col("level") == "feature") == pl.col("feature").is_not_null(),
            "only feature rows name a feature",
        ),
        _row_check(
            (pl.col("level") == "group_by_fold") == pl.col("fold").is_not_null(),
            "only per-fold rows name a fold",
        ),
    ],
    strict=True,
    ordered=True,
    name="contribution_summary",
)
