// Pure helpers for the private ward map (tasks T5.4m and G9, decisions L2, W12, P11): reading
// the outline files, joining them to the site's ward index on ward_id, and colouring wards.
// Nothing here touches the network or the DOM, so the tests can run it in plain Node.
//
// Wording follows docs/responsible-ai.md: a difference shows two methods disagree. It does not
// show which one is closer, so the classes say "above" and "below", never fault. Wards are
// never ranked (W3): the colour key lists classes of difference with no counts, and every list
// of wards is in ward code order.

import type { Ward } from './wards'

// PROVISIONAL credit (decisions W12, L2). MDB's reply is not filed, so the wording MDB asked
// for is unknown. This plain line stands in until the reply is quoted in docs/data-sources.md
// and its terms are recorded. Replace it with MDB's own wording then. Do not invent terms.
export const MDB_CREDIT_PROVISIONAL = 'Ward boundaries: Municipal Demarcation Board'

export const INTERVAL_LABEL = '90% interval'

export type Bounds = [number, number, number, number]

export interface ProvinceEntry {
  province: string
  file: string
  wards: number
  bytes: number
  bounds: Bounds
}

export interface OutlineIndex {
  boundary_year: number
  tolerance_m: number
  provinces: ProvinceEntry[]
}

export interface OutlineProperties {
  ward_id: string
  boundary_year: number
}

export interface OutlineFeature {
  type: 'Feature'
  properties: OutlineProperties
  geometry: { type: 'Polygon' | 'MultiPolygon'; coordinates: unknown }
}

export interface OutlineCollection {
  type: 'FeatureCollection'
  features: OutlineFeature[]
}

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

export type ColourMode = 'difference' | 'residual'

export class MapDataError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'MapDataError'
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

const isNumber = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value)

export function parseIndex(value: unknown): OutlineIndex {
  if (!isRecord(value) || !Array.isArray(value.provinces) || value.boundary_year !== 2020) {
    throw new MapDataError('the outline index has no provinces list or is not on 2020 wards')
  }
  for (const [i, entry] of value.provinces.entries()) {
    if (
      !isRecord(entry) ||
      typeof entry.province !== 'string' ||
      typeof entry.file !== 'string' ||
      !isNumber(entry.wards) ||
      !isNumber(entry.bytes) ||
      !Array.isArray(entry.bounds) ||
      entry.bounds.length !== 4 ||
      !entry.bounds.every(isNumber)
    ) {
      throw new MapDataError(`provinces[${i}] lacks a province, file, ward count, size or bounds`)
    }
  }
  if (value.provinces.length === 0) throw new MapDataError('the outline index lists no provinces')
  return value as unknown as OutlineIndex
}

export function parseOutlines(value: unknown): OutlineCollection {
  if (!isRecord(value) || value.type !== 'FeatureCollection' || !Array.isArray(value.features)) {
    throw new MapDataError('the outline file is not a GeoJSON FeatureCollection')
  }
  if (value.features.length === 0) throw new MapDataError('the outline file has no wards')
  for (const [i, feature] of value.features.entries()) {
    const props: unknown = isRecord(feature) ? feature.properties : null
    if (!isRecord(props) || typeof props.ward_id !== 'string' || props.boundary_year !== 2020) {
      throw new MapDataError(`outline ${i} lacks a string ward_id or boundary_year 2020`)
    }
  }
  return value as unknown as OutlineCollection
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
      !isNumber(ward.log_error)
    ) {
      throw new MapDataError(
        `residuals.wards[${i}] lacks a string ward_code, boundary_year 2020 or a log_error number`,
      )
    }
  }
  if (value.wards.length === 0) throw new MapDataError('the residuals file has no wards')
  return value as unknown as ResidualsFile
}

// Colour scales -----------------------------------------------------------------------------

export const NO_DATA_COLOUR = '#a3a199'

export interface Class {
  /** Lower bound, inclusive. The first class has no lower bound. */
  from: number
  colour: string
  label: string
}

// Estimate compared with Stats SA's figure, as a fraction of Stats SA's figure. A diverging
// purple to orange scale that stays readable with common colour vision differences.
export const DIFFERENCE_CLASSES: Class[] = [
  { from: -Infinity, colour: '#5e3c99', label: 'Estimate more than 25% below the Stats SA figure' },
  { from: -0.25, colour: '#b2abd2', label: 'Estimate 10% to 25% below' },
  { from: -0.1, colour: '#f7f7f7', label: 'Within 10% of the Stats SA figure' },
  { from: 0.1, colour: '#fdb863', label: 'Estimate 10% to 25% above' },
  { from: 0.25, colour: '#d95f02', label: 'Estimate more than 25% above the Stats SA figure' },
]

// Out-of-fold log error of the national model, with the edges at ln(0.75), ln(0.9), ln(1.1)
// and ln(1.25): the same 10% and 25% marks as the classes above, on the ratio of the estimate to
// the Stats SA figure. A positive log error means the estimate is above that figure.
export const RESIDUAL_CLASSES: Class[] = [
  { from: -Infinity, colour: '#5e3c99', label: 'Estimate more than 25% below the Stats SA figure' },
  { from: Math.log(0.75), colour: '#b2abd2', label: 'Estimate 10% to 25% below' },
  { from: Math.log(0.9), colour: '#f7f7f7', label: 'Within 10% of the Stats SA figure' },
  { from: Math.log(1.1), colour: '#fdb863', label: 'Estimate 10% to 25% above' },
  { from: Math.log(1.25), colour: '#d95f02', label: 'Estimate more than 25% above the Stats SA figure' },
]

export function classIndex(value: number, classes: readonly Class[]): number {
  let found = 0
  for (const [i, item] of classes.entries()) {
    if (value >= item.from) found = i
  }
  return found
}

export interface Scale {
  classes: Class[]
  /** The colour of one ward. A ward with nothing to compare gets NO_DATA_COLOUR. */
  colourOf: (wardId: string) => string
}

export function buildScale(
  mode: ColourMode,
  wards: ReadonlyMap<string, Ward>,
  residuals: ReadonlyMap<string, number>,
): Scale {
  if (mode === 'residual') {
    return {
      classes: RESIDUAL_CLASSES,
      colourOf: (id) => {
        const logError = residuals.get(id)
        if (logError === undefined) return NO_DATA_COLOUR
        return RESIDUAL_CLASSES[classIndex(logError, RESIDUAL_CLASSES)]?.colour ?? NO_DATA_COLOUR
      },
    }
  }
  return {
    classes: DIFFERENCE_CLASSES,
    colourOf: (id) => {
      const ward = wards.get(id)
      if (!ward || ward.differencePct === null) return NO_DATA_COLOUR
      return (
        DIFFERENCE_CLASSES[classIndex(ward.differencePct, DIFFERENCE_CLASSES)]?.colour ??
        NO_DATA_COLOUR
      )
    },
  }
}

/** All the provinces' outlines in one collection, each with a `fill` property for the paint. */
export function colouredCollection(
  collections: readonly OutlineCollection[],
  scale: Scale,
): OutlineCollection {
  return {
    type: 'FeatureCollection',
    features: collections.flatMap((collection) =>
      collection.features.map((feature) => ({
        ...feature,
        properties: { ...feature.properties, fill: scale.colourOf(feature.properties.ward_id) },
      })),
    ),
  }
}

/** How many wards the site lists that no loaded outline file draws. Counted, never dropped. */
export function undrawn(wards: readonly Ward[], collections: readonly OutlineCollection[]): number {
  const drawn = new Set(collections.flatMap((c) => c.features.map((f) => f.properties.ward_id)))
  return wards.filter((ward) => !drawn.has(ward.id)).length
}

// Text --------------------------------------------------------------------------------------

/** A log error as a ratio to the Stats SA figure, with the log error itself. */
export function residualText(logError: number | undefined): string {
  if (logError === undefined) return 'not available'
  const ratio = Math.exp(logError) - 1
  const percent = `${(ratio * 100).toFixed(1)}%`
  const log = `${logError > 0 ? '+' : ''}${logError.toFixed(3)}`
  return `${ratio > 0 ? '+' : ''}${percent} (log error ${log})`
}

// Bounds ------------------------------------------------------------------------------------

export function boundsOf(feature: OutlineFeature): Bounds {
  let west = Infinity
  let south = Infinity
  let east = -Infinity
  let north = -Infinity
  const visit = (value: unknown): void => {
    if (Array.isArray(value) && typeof value[0] === 'number' && typeof value[1] === 'number') {
      west = Math.min(west, value[0])
      east = Math.max(east, value[0])
      south = Math.min(south, value[1])
      north = Math.max(north, value[1])
    } else if (Array.isArray(value)) {
      value.forEach(visit)
    }
  }
  visit(feature.geometry.coordinates)
  return [west, south, east, north]
}

export function unionBounds(boxes: readonly Bounds[]): Bounds {
  return [
    Math.min(...boxes.map((b) => b[0])),
    Math.min(...boxes.map((b) => b[1])),
    Math.max(...boxes.map((b) => b[2])),
    Math.max(...boxes.map((b) => b[3])),
  ]
}
