// Pure helpers for the private ward map (task T5.4m, decision P11): reading the two private
// files, joining them on ward_id, and colouring wards. Nothing here touches the network or the
// DOM, so the tests can run it in plain Node.
//
// Wording follows docs/responsible-ai.md: a difference shows two methods disagree. It does not
// show which one is closer, so the colours say "above" and "below", never fault.

export const INTERVAL_LABEL = '90% interval' // the level the export rounds outward from

export interface WardRecord {
  ward_code: string
  boundary_year: number
  ward_number: number
  municipality_name: string
  district_code: string
  estimate: number
  interval_low: number
  interval_high: number
  statssa_figure: number
  difference: number
  difference_pct: number | null
}

export interface EstimatesFile {
  title: string
  pilot_notice: string
  disclaimer: string
  statssa_source: string
  wards: WardRecord[]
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

export interface OutlineProperties {
  ward_id: string
  boundary_year: number
  area_km2: number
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

export type ColourMode = 'difference' | 'density' | 'residual'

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

function parseWard(value: unknown, index: number): WardRecord {
  if (!isRecord(value)) throw new MapDataError(`wards[${index}] is not an object`)
  const text = ['ward_code', 'municipality_name', 'district_code']
  const numbers = [
    'boundary_year',
    'ward_number',
    'estimate',
    'interval_low',
    'interval_high',
    'statssa_figure',
    'difference',
  ]
  for (const key of text) {
    if (typeof value[key] !== 'string') throw new MapDataError(`wards[${index}].${key} is not text`)
  }
  for (const key of numbers) {
    if (!isNumber(value[key])) throw new MapDataError(`wards[${index}].${key} is not a number`)
  }
  if (value.difference_pct !== null && !isNumber(value.difference_pct)) {
    throw new MapDataError(`wards[${index}].difference_pct is not a number or null`)
  }
  if (value.boundary_year !== 2020) throw new MapDataError(`wards[${index}] is not on 2020 wards`)
  return value as unknown as WardRecord
}

export function parseEstimates(value: unknown): EstimatesFile {
  if (!isRecord(value) || !Array.isArray(value.wards)) {
    throw new MapDataError('the ward estimates file has no wards list')
  }
  for (const key of ['title', 'pilot_notice', 'disclaimer', 'statssa_source']) {
    if (typeof value[key] !== 'string') throw new MapDataError(`the ward estimates file has no ${key}`)
  }
  const wards = value.wards.map(parseWard)
  if (wards.length === 0) throw new MapDataError('the ward estimates file has no wards')
  return { ...(value as unknown as EstimatesFile), wards }
}

export function parseOutlines(value: unknown): OutlineCollection {
  if (!isRecord(value) || value.type !== 'FeatureCollection' || !Array.isArray(value.features)) {
    throw new MapDataError('the outline file is not a GeoJSON FeatureCollection')
  }
  if (value.features.length === 0) throw new MapDataError('the outline file has no wards')
  for (const [i, feature] of value.features.entries()) {
    const props: unknown = isRecord(feature) ? feature.properties : null
    if (
      !isRecord(props) ||
      typeof props.ward_id !== 'string' ||
      props.boundary_year !== 2020 ||
      !isNumber(props.area_km2)
    ) {
      throw new MapDataError(`outline ${i} lacks a string ward_id, boundary_year 2020 or area_km2`)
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

export interface Joined {
  collection: OutlineCollection
  byCode: Map<string, WardRecord>
  /** Log error per ward code. Empty when the residuals file was not built. */
  residuals: Map<string, number>
  /** Outlines with no ward record. They are drawn grey and counted, never dropped silently. */
  unmatched: number
}

export function join(
  collection: OutlineCollection,
  estimates: EstimatesFile,
  residuals?: ResidualsFile | null,
): Joined {
  const byCode = new Map(estimates.wards.map((ward) => [ward.ward_code, ward]))
  const unmatched = collection.features.filter((f) => !byCode.has(f.properties.ward_id)).length
  const logErrors = new Map((residuals?.wards ?? []).map((ward) => [ward.ward_code, ward.log_error]))
  return { collection, byCode, residuals: logErrors, unmatched }
}

// Colour scales -----------------------------------------------------------------------------

export const NO_DATA_COLOUR = '#c9c7c0'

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
  { from: -0.1, colour: '#f1efe9', label: 'Within 10% of the Stats SA figure' },
  { from: 0.1, colour: '#fdb863', label: 'Estimate 10% to 25% above' },
  { from: 0.25, colour: '#d95f02', label: 'Estimate more than 25% above the Stats SA figure' },
]

// Out-of-fold log error of the national model, with the edges at ln(0.75), ln(0.9), ln(1.1)
// and ln(1.25): the same 10% and 25% marks as the classes above, on the ratio of the estimate to
// the Stats SA figure. A positive log error means the estimate is above that figure.
export const RESIDUAL_CLASSES: Class[] = [
  { from: -Infinity, colour: '#5e3c99', label: 'Estimate more than 25% below the Stats SA figure' },
  { from: Math.log(0.75), colour: '#b2abd2', label: 'Estimate 10% to 25% below' },
  { from: Math.log(0.9), colour: '#f1efe9', label: 'Within 10% of the Stats SA figure' },
  { from: Math.log(1.1), colour: '#fdb863', label: 'Estimate 10% to 25% above' },
  { from: Math.log(1.25), colour: '#d95f02', label: 'Estimate more than 25% above the Stats SA figure' },
]

const DENSITY_COLOURS = ['#edf8fb', '#b3cde3', '#8c96c6', '#8856a7', '#810f7c']

export function classIndex(value: number, classes: readonly Class[]): number {
  let found = 0
  for (const [i, item] of classes.entries()) {
    if (value >= item.from) found = i
  }
  return found
}

function roundedLabel(value: number): string {
  const magnitude = value >= 1000 ? 100 : value >= 100 ? 10 : 1
  return (Math.round(value / magnitude) * magnitude).toLocaleString('en-ZA')
}

/** Five equal-count classes of people per km2, with the breaks written in the labels. */
export function densityClasses(densities: readonly number[]): Class[] {
  const sorted = [...densities].filter(isNumber).sort((a, b) => a - b)
  if (sorted.length === 0) return []
  const at = (fraction: number): number =>
    sorted[Math.min(sorted.length - 1, Math.floor(fraction * sorted.length))] ?? 0
  const breaks = [0.2, 0.4, 0.6, 0.8].map(at)
  const names = breaks.map(roundedLabel)
  return DENSITY_COLOURS.map((colour, i) => ({
    from: i === 0 ? -Infinity : (breaks[i - 1] ?? 0),
    colour,
    label:
      i === 0
        ? `Fewer than ${names[0]} people per km2`
        : i === DENSITY_COLOURS.length - 1
          ? `${names[i - 1]} or more people per km2`
          : `${names[i - 1]} to ${names[i]} people per km2`,
  }))
}

export function densityOf(ward: WardRecord, areaKm2: number): number {
  return areaKm2 > 0 ? ward.estimate / areaKm2 : 0
}

export interface Scale {
  classes: Class[]
  colourOf: (code: string, areaKm2: number) => string
}

export function buildScale(mode: ColourMode, joined: Joined): Scale {
  if (mode === 'residual') {
    return {
      classes: RESIDUAL_CLASSES,
      colourOf: (code) => {
        const logError = joined.residuals.get(code)
        if (logError === undefined) return NO_DATA_COLOUR
        return RESIDUAL_CLASSES[classIndex(logError, RESIDUAL_CLASSES)]?.colour ?? NO_DATA_COLOUR
      },
    }
  }
  if (mode === 'difference') {
    return {
      classes: DIFFERENCE_CLASSES,
      colourOf: (code) => {
        const ward = joined.byCode.get(code)
        if (!ward || ward.difference_pct === null) return NO_DATA_COLOUR
        return DIFFERENCE_CLASSES[classIndex(ward.difference_pct, DIFFERENCE_CLASSES)]?.colour ?? NO_DATA_COLOUR
      },
    }
  }
  const densities = joined.collection.features.flatMap((f) => {
    const ward = joined.byCode.get(f.properties.ward_id)
    return ward ? [densityOf(ward, f.properties.area_km2)] : []
  })
  const classes = densityClasses(densities)
  return {
    classes,
    colourOf: (code, areaKm2) => {
      const ward = joined.byCode.get(code)
      if (!ward) return NO_DATA_COLOUR
      return classes[classIndex(densityOf(ward, areaKm2), classes)]?.colour ?? NO_DATA_COLOUR
    },
  }
}

/** The outlines with a `fill` property added, for the map's paint expression. */
export function colouredCollection(joined: Joined, scale: Scale): OutlineCollection {
  return {
    type: 'FeatureCollection',
    features: joined.collection.features.map((feature) => ({
      ...feature,
      properties: {
        ...feature.properties,
        fill: scale.colourOf(feature.properties.ward_id, feature.properties.area_km2),
      },
    })),
  }
}

// Text --------------------------------------------------------------------------------------

const people = (value: number): string => value.toLocaleString('en-ZA')

export function signedPeople(value: number): string {
  return value > 0 ? `+${people(value)}` : people(value)
}

export function signedPercent(fraction: number | null): string {
  if (fraction === null) return 'not available'
  const text = `${(fraction * 100).toFixed(1)}%`
  return fraction > 0 ? `+${text}` : text
}

export const estimateText = (ward: WardRecord): string => people(ward.estimate)

export const intervalText = (ward: WardRecord): string =>
  `${people(ward.interval_low)} to ${people(ward.interval_high)}`

export const statssaText = (ward: WardRecord): string => people(ward.statssa_figure)

export function differenceText(ward: WardRecord): string {
  return `${signedPeople(ward.difference)} (${signedPercent(ward.difference_pct)})`
}

/** A log error as a ratio to the Stats SA figure, with the log error itself. */
export function residualText(logError: number | undefined): string {
  if (logError === undefined) return 'not available'
  const ratio = Math.exp(logError) - 1
  const percent = `${(ratio * 100).toFixed(1)}%`
  const log = `${logError > 0 ? '+' : ''}${logError.toFixed(3)}`
  return `${ratio > 0 ? '+' : ''}${percent} (log error ${log})`
}

/** Case-insensitive match on municipality name, ward code, ward number or district. */
export function matchesFilter(ward: WardRecord, query: string): boolean {
  const needle = query.trim().toLowerCase()
  if (needle === '') return true
  return [ward.municipality_name, ward.ward_code, String(ward.ward_number), ward.district_code].some(
    (field) => field.toLowerCase().includes(needle),
  )
}

export function boundsOf(feature: OutlineFeature): [number, number, number, number] {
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

export function collectionBounds(collection: OutlineCollection): [number, number, number, number] {
  const boxes = collection.features.map(boundsOf)
  return [
    Math.min(...boxes.map((b) => b[0])),
    Math.min(...boxes.map((b) => b[1])),
    Math.max(...boxes.map((b) => b[2])),
    Math.max(...boxes.map((b) => b[3])),
  ]
}
