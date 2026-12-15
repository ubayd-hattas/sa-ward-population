// Figures quoted in public copy. Each one is copied from docs/results.md, and
// tests/figures.test.ts reads that file and fails if any of them drifts.
//
// Only the district-grouped 5-fold run (the primary one) is quoted for the width tail.
// The 24.2% below is the pooled row of the leave-one-province-out table, as results.md states it.

export const FIGURES = {
  wards: 4468,
  /** Share of wards whose Stats SA figure lies inside the 90% interval, district-grouped 5-fold. */
  coverage90Percent: 90.9,
  /** Median 90% interval width, as a percent of the estimate. */
  medianWidthPercent: 100,
  /** 10% of wards have an interval wider than this percent of the estimate. */
  tail10Percent: 185,
  /** 1% of wards have an interval wider than this percent of the estimate. */
  tail1Percent: 996,
  /** The widest interval, as a multiple of its own estimate. */
  widestTimes: 34.8,
  /** How Stats SA's ward figures were made, as docs/results.md states it (counts of wards). */
  statsSa: { pesAdjusted: 4349, raked: 119, unresolved: 287 },
  /** The coverage target for the 90% interval (decision M11), in percent. */
  targetLow: 88,
  targetHigh: 92,
  pooled: {
    wards: 33,
    medianWidthPercent: 978,
    coveragePercent: 63.6,
    coverageLeaveOneProvincePercent: 24.2,
    medianDifferencePercent: 94.1,
  },
} as const

/** The sentence results.md and every ward file use for what an interval does not cover. */
export const INTERVAL_NOTE =
  "The interval covers model error only. It does not cover uncertainty in Stats SA's ward figures or in the census itself."

/** Decision W7: this line is in the header of every page. */
export const HEADER_LINE = 'Independent model estimate, not an official statistic'

export const RELEASE_REPO = 'https://github.com/ubayd-hattas/sa-ward-population'
