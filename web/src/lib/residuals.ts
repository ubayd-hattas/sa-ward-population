// Pure helpers for the private log error view (decisions M25, P18, P25). Only the private build
// imports this file (tests/wardMap.test.ts checks it), so nothing here reaches web/out.
import { DIFFERENCE_CLASSES, MapDataError, NO_DATA_COLOUR, classIndex, type Class, type Scale } from './wardMap'

/** One ward's out-of-fold log error: ln(model estimate) minus ln(Stats SA figure). */
export interface ResidualRecord {
  ward_code: string
  boundary_year: number
  log_error: number
}

export interface ResidualsFile {
  title: string
  scheme: string
  definition: string
  wards: ResidualRecord[]
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function parseResiduals(value: unknown): ResidualsFile {
  if (!isRecord(value) || !Array.isArray(value.wards)) {
    throw new MapDataError('the residuals file has no wards list')
  }
  for (const key of ['title', 'scheme', 'definition']) {
    if (typeof value[key] !== 'string') throw new MapDataError(`the residuals file has no ${key}`)
  }
  for (const [i, ward] of value.wards.entries()) {
    if (
      !isRecord(ward) ||
      typeof ward.ward_code !== 'string' ||
      ward.boundary_year !== 2020 ||
      typeof ward.log_error !== 'number' ||
      !Number.isFinite(ward.log_error)
    ) {
      throw new MapDataError(
        `residuals.wards[${i}] lacks a string ward_code, boundary_year 2020 or a log_error number`,
      )
    }
  }
  if (value.wards.length === 0) throw new MapDataError('the residuals file has no wards')
  return value as unknown as ResidualsFile
}

// The same colours and the same 10% and 25% marks as the public difference view, on the ratio of
// the estimate to the Stats SA figure. A positive log error means the estimate is above it.
const EDGES = [-Infinity, Math.log(0.75), Math.log(0.9), Math.log(1.1), Math.log(1.25)]
export const RESIDUAL_CLASSES: Class[] = DIFFERENCE_CLASSES.map((item, i) => ({
  ...item,
  from: EDGES[i] ?? item.from,
}))

export function residualScale(residuals: ReadonlyMap<string, number>): Scale {
  return {
    classes: RESIDUAL_CLASSES,
    colourOf: ({ ward_id: id }) => {
      const logError = residuals.get(id)
      if (logError === undefined) return NO_DATA_COLOUR
      return RESIDUAL_CLASSES[classIndex(logError, RESIDUAL_CLASSES)]?.colour ?? NO_DATA_COLOUR
    },
  }
}

/** A log error as a ratio to the Stats SA figure, with the log error itself. */
export function residualText(logError: number | undefined): string {
  if (logError === undefined) return 'not available'
  const ratio = Math.exp(logError) - 1
  const percent = `${(ratio * 100).toFixed(1)}%`
  const log = `${logError > 0 ? '+' : ''}${logError.toFixed(3)}`
  return `${ratio > 0 ? '+' : ''}${percent} (log error ${log})`
}
