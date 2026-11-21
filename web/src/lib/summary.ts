import { percent, decimal, methodName } from './format'
import type { CoverageRow, MethodRow, Results } from './results'

type Metric = 'median_abs_pct_error' | 'rmse_log_density' | 'median_abs_municipal_error'

export interface Comparison {
  metric: Metric
  label: string
  model: MethodRow
  best: MethodRow
  /** True when the model has the lower (better) value. */
  modelLower: boolean
  sentence: string
}

const METRIC_LABELS: Record<Metric, string> = {
  median_abs_pct_error: 'Median ward error',
  rmse_log_density: 'RMSE of log density',
  median_abs_municipal_error: 'Median municipal error',
}

function show(metric: Metric, value: number): string {
  return metric === 'rmse_log_density' ? decimal(value) : percent(value)
}

/** The model against the best baseline for one metric, on the same folds (decision M7b). */
export function compareWithBest(results: Results, metric: Metric): Comparison | null {
  const model = results.model[0]
  if (!model || results.baselines.length === 0) return null
  const best = results.baselines.reduce((a, b) => (b[metric] < a[metric] ? b : a))
  const modelLower = model[metric] < best[metric]
  const gap = Math.abs(model[metric] - best[metric])
  const gapText =
    metric === 'rmse_log_density' ? decimal(gap) : `${(gap * 100).toFixed(1)} points`
  const sentence =
    `${METRIC_LABELS[metric]}: the model estimate is ${show(metric, model[metric])} and the best ` +
    `baseline, ${methodName(best.method)}, is ${show(metric, best[metric])}. ` +
    `The ${modelLower ? 'model' : 'baseline'} is lower by ${gapText}.`
  return { metric, label: METRIC_LABELS[metric], model, best, modelLower, sentence }
}

export interface CoverageSummary {
  overall: CoverageRow | null
  districts: CoverageRow[]
  insideTarget: boolean | null
  smallest: CoverageRow | null
  /** How far one ward moves coverage in the smallest district, in percentage points. */
  onWardPoints: number | null
  cityRow: CoverageRow | null
}

export function summariseCoverage(results: Results): CoverageSummary {
  const rows = results.coverage_by_district
  const overall = rows.find((r) => r.district_code === 'All') ?? null
  const districts = rows.filter((r) => r.district_code !== 'All')
  const [low, high] = results.coverage_target
  const smallest =
    districts.length > 0 ? districts.reduce((a, b) => (b.wards < a.wards ? b : a)) : null
  return {
    overall,
    districts,
    insideTarget: overall ? overall.coverage >= low && overall.coverage <= high : null,
    smallest,
    onWardPoints: smallest ? 100 / smallest.wards : null,
    cityRow: districts.find((r) => r.district_code === 'CPT') ?? null,
  }
}

export function targetText(results: Results): string {
  const [low, high] = results.coverage_target
  return `${Math.round(low * 100)} to ${Math.round(high * 100)}%`
}
