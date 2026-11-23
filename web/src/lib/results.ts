// Reads the public release files at build time. The site never reads private/ (decisions P7, O2).
import fs from 'node:fs'
import path from 'node:path'

export interface MethodRow {
  method: string
  wards: number
  median_abs_pct_error: number
  rmse_log_density: number
  mean_signed_log_error: number
  within_10pct: number
  within_25pct: number
  within_50pct: number
  municipalities: number
  median_abs_municipal_error: number
}

export interface ComparisonRow {
  method: string
  random_5fold_median_abs_pct_error: number
  pilot_wc_median_abs_pct_error: number
}

export interface CoverageRow {
  district_code: string
  fold: number | null
  wards: number
  calibration_wards: number | null
  width_log: number | null
  coverage: number
  below: number
  above: number
  median_width_pct: number
}

/** Overall counts for the whole province only: no district or municipality (decision W11). */
export interface MunicipalSummary {
  municipalities: number
  inside: number
  below: number
  above: number
  coverage: number
  median_width_pct: number
  median_abs_municipal_error: number
  interval_level: number
}

export interface Results {
  title: string
  estimate_year: number
  pilot_notice: string
  disclaimer: string
  model_version: string
  notes: string[]
  baselines: MethodRow[]
  model: MethodRow[]
  model_beside_baselines: MethodRow[]
  random_vs_spatial: ComparisonRow[]
  coverage_by_district: CoverageRow[]
  interval_level: number
  coverage_target: [number, number]
  municipal_summary: MunicipalSummary
}

export interface Manifest {
  model_version: string
  written: string
  files: Record<string, string>
}

export class DataError extends Error {
  constructor(message: string) {
    super(`Pilot data: ${message}`)
    this.name = 'DataError'
  }
}

const DATA_DIR = path.join(process.cwd(), 'public', 'data')

function readJson(name: string): unknown {
  const file = path.join(DATA_DIR, name)
  if (!fs.existsSync(file)) {
    throw new DataError(
      `${name} is missing from web/public/data. Run "npm run prepare-data" ` +
        '(set PILOT_RELEASE_DIR, or PILOT_USE_FIXTURE=1 for the synthetic fixture).',
    )
  }
  try {
    return JSON.parse(fs.readFileSync(file, 'utf-8'))
  } catch (error) {
    throw new DataError(`${name} is not valid JSON: ${(error as Error).message}`)
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function requireText(source: Record<string, unknown>, key: string): string {
  const value = source[key]
  if (typeof value !== 'string' || value.length === 0) {
    throw new DataError(`results.json has no text in "${key}".`)
  }
  return value
}

function requireRows<T>(source: Record<string, unknown>, key: string, numbers: string[]): T[] {
  const value = source[key]
  if (!Array.isArray(value)) throw new DataError(`results.json "${key}" is not a list.`)
  for (const [i, row] of value.entries()) {
    if (!isRecord(row)) throw new DataError(`results.json ${key}[${i}] is not an object.`)
    for (const field of numbers) {
      if (typeof row[field] !== 'number' || !Number.isFinite(row[field])) {
        throw new DataError(`results.json ${key}[${i}].${field} is not a number.`)
      }
    }
  }
  return value as T[]
}

const METHOD_NUMBERS = [
  'wards',
  'median_abs_pct_error',
  'rmse_log_density',
  'mean_signed_log_error',
  'within_10pct',
  'within_25pct',
  'within_50pct',
  'municipalities',
  'median_abs_municipal_error',
]

// The top-level keys of results.json in the release schema (src/wardpop/export/pilot.py
// build_schema). A Python test checks this list against the schema.
export const RESULTS_KEYS = [
  'title',
  'estimate_year',
  'pilot',
  'pilot_notice',
  'disclaimer',
  'model_version',
  'notes',
  'baselines',
  'model',
  'model_beside_baselines',
  'random_vs_spatial',
  'coverage_by_district',
  'interval_level',
  'coverage_target',
  'municipal_summary',
]

const MUNICIPAL_COUNTS = ['municipalities', 'inside', 'below', 'above']

const MUNICIPAL_NUMBERS = [
  'municipalities',
  'inside',
  'below',
  'above',
  'coverage',
  'median_width_pct',
  'median_abs_municipal_error',
  'interval_level',
]

/** Parse and check a results.json document. Throws DataError with the first fault found. */
export function parseResults(raw: unknown): Results {
  if (!isRecord(raw)) throw new DataError('results.json is not an object.')
  const title = requireText(raw, 'title')
  if (!title.includes('2022') || raw.estimate_year !== 2022) {
    throw new DataError('results.json does not say 2022 (decision W7).')
  }
  const target: unknown = raw.coverage_target
  const [targetLow, targetHigh] = Array.isArray(target) ? (target as unknown[]) : []
  if (
    !Array.isArray(target) ||
    target.length !== 2 ||
    typeof targetLow !== 'number' ||
    typeof targetHigh !== 'number'
  ) {
    throw new DataError('results.json "coverage_target" is not two numbers.')
  }
  if (typeof raw.interval_level !== 'number') {
    throw new DataError('results.json "interval_level" is not a number.')
  }
  if (!Array.isArray(raw.notes) || !raw.notes.every((n) => typeof n === 'string')) {
    throw new DataError('results.json "notes" is not a list of text.')
  }
  const municipal = raw.municipal_summary
  if (!isRecord(municipal)) {
    throw new DataError('results.json has no "municipal_summary" object.')
  }
  for (const field of MUNICIPAL_NUMBERS) {
    if (typeof municipal[field] !== 'number' || !Number.isFinite(municipal[field])) {
      throw new DataError(`results.json municipal_summary.${field} is not a number.`)
    }
  }
  // Overall counts only (decision W11): any other key could carry a district or a place.
  const extra = Object.keys(municipal).filter((key) => !MUNICIPAL_NUMBERS.includes(key))
  if (extra.length > 0) {
    throw new DataError(`results.json municipal_summary has unexpected keys: ${extra.join(', ')}.`)
  }
  for (const field of MUNICIPAL_COUNTS) {
    const value = municipal[field] as number
    if (!Number.isInteger(value) || value < 0) {
      throw new DataError(`results.json municipal_summary.${field} is not a whole number of 0 or more.`)
    }
  }
  const counts = municipal as unknown as MunicipalSummary
  if (counts.inside + counts.below + counts.above !== counts.municipalities) {
    throw new DataError('results.json municipal_summary: inside, below and above do not add up.')
  }
  const unknown = Object.keys(raw).filter((key) => !RESULTS_KEYS.includes(key))
  if (unknown.length > 0) {
    throw new DataError(
      `results.json has unexpected top-level keys: ${unknown.join(', ')}. Only the keys in the ` +
        'release schema are read (decision W11).',
    )
  }
  const coverage = requireRows<CoverageRow>(raw, 'coverage_by_district', [
    'wards',
    'coverage',
    'below',
    'above',
    'median_width_pct',
  ])
  return {
    title,
    estimate_year: 2022,
    pilot_notice: requireText(raw, 'pilot_notice'),
    disclaimer: requireText(raw, 'disclaimer'),
    model_version: requireText(raw, 'model_version'),
    notes: raw.notes as string[],
    baselines: requireRows<MethodRow>(raw, 'baselines', METHOD_NUMBERS),
    model: requireRows<MethodRow>(raw, 'model', METHOD_NUMBERS),
    model_beside_baselines: requireRows<MethodRow>(raw, 'model_beside_baselines', METHOD_NUMBERS),
    random_vs_spatial: requireRows<ComparisonRow>(raw, 'random_vs_spatial', [
      'random_5fold_median_abs_pct_error',
      'pilot_wc_median_abs_pct_error',
    ]),
    coverage_by_district: coverage,
    interval_level: raw.interval_level,
    coverage_target: [targetLow, targetHigh],
    municipal_summary: municipal as unknown as MunicipalSummary,
  }
}

/** The exact W4 sentence, read from the row for decision W4 in docs/decisions.md. */
export function readW4Sentence(decisionsText: string): string {
  const row = decisionsText.split('\n').find((line) => line.startsWith('| W4 |'))
  const sentence = row?.match(/with this sentence beside them: "([^"]+)"/)?.[1]
  if (!sentence) throw new DataError('docs/decisions.md has no W4 sentence to compare with.')
  return sentence
}

/** Throws unless the notice in results.json is the W4 sentence, character for character. */
export function checkPilotNotice(notice: string, w4Sentence: string): void {
  if (notice !== w4Sentence) {
    throw new DataError(
      'pilot_notice in results.json is not the W4 sentence in docs/decisions.md. ' +
        `Found: "${notice}". Expected: "${w4Sentence}".`,
    )
  }
}

export function loadResults(): Results {
  const results = parseResults(readJson('results.json'))
  const decisions = path.join(process.cwd(), '..', 'docs', 'decisions.md')
  if (!fs.existsSync(decisions)) {
    throw new DataError('docs/decisions.md is not found next to web/, so W4 cannot be checked.')
  }
  checkPilotNotice(results.pilot_notice, readW4Sentence(fs.readFileSync(decisions, 'utf-8')))
  return results
}

export function loadManifest(): Manifest {
  return parseManifest(readJson('manifest.json'))
}

/** Parse and check a manifest.json document. Throws DataError when a field is missing or empty. */
export function parseManifest(raw: unknown): Manifest {
  if (
    !isRecord(raw) ||
    typeof raw.model_version !== 'string' ||
    typeof raw.written !== 'string' ||
    raw.written.trim().length === 0
  ) {
    throw new DataError('manifest.json is missing model_version or written, or written is empty.')
  }
  const files = isRecord(raw.files) ? (raw.files as Record<string, string>) : {}
  return { model_version: raw.model_version, written: raw.written, files }
}

/** True for the invented numbers in the test fixture. The site says so on every page. */
export function isSynthetic(results: Results): boolean {
  return results.model_version.startsWith('synthetic')
}
