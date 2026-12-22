// Pure helpers for the ward map (decisions L10, W12, W20, P25): reading the outline files, joining
// them to the site's ward index on ward_id, and colouring wards. Nothing here touches the network
// or the DOM, so the tests can run it in plain Node.
//
// Wording follows docs/responsible-ai.md: a difference shows two methods disagree. It does not
// show which one is closer, so the classes say "above" and "below", never fault. Wards are
// never ranked (W3): the colour key lists classes with no counts, and every list of wards is in
// ward code order.

import { count } from './format'
import type { Ward } from './wards'

/** The credit on the map (decision W20). If MDB asks for other wording, it replaces this. */
export const MDB_CREDIT =
  'Ward boundaries: Municipal Demarcation Board, 2020 delimitation. Simplified for display.'
export const MDB_PORTAL = 'https://dataportal-mdb-sa.opendata.arcgis.com/'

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
  /** Measured before simplifying, in an equal-area projection. */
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
    if (!isRecord(props) || typeof props.ward_id !== 'string' || props.boundary_year !== 2020 || !isNumber(props.area_km2) || props.area_km2 <= 0) {
      throw new MapDataError(`outline ${i} lacks a string ward_id, boundary_year 2020 or an area_km2 above 0`)
    }
  }
  return value as unknown as OutlineCollection
}

// Colour scales -----------------------------------------------------------------------------

export const NO_DATA_COLOUR = '#a3a199'

export interface Class {
  /** Lower bound, inclusive. The first class has no lower bound. */
  from: number
  colour: string
  label: string
}

// The model's estimate of people per km2. Wards are drawn to hold similar numbers of voters
// within a municipality, and across the country their areas differ by a factor of over 100,000.
// Colouring by the number of people would let the largest, emptiest wards fill the picture. Dividing by area removes that. The breaks are
// fixed powers of ten, not quantiles, so no ward's colour depends on its rank (W3). One green
// hue, light to dark.
export const POPULATION_CLASSES: Class[] = [
  { from: -Infinity, colour: '#e9f7ef', label: 'Under 1 person per km²' },
  { from: 1, colour: '#b9e4cd', label: '1 to 10' },
  { from: 10, colour: '#79c8a4', label: '10 to 100' },
  { from: 100, colour: '#36a07b', label: '100 to 1,000' },
  { from: 1000, colour: '#0f6e56', label: '1,000 to 10,000' },
  { from: 10000, colour: '#06362b', label: '10,000 or more' },
]

// Estimate compared with Stats SA's figure, as a fraction of Stats SA's figure. A diverging
// purple to orange scale that stays readable with common colour vision differences.
export const DIFFERENCE_CLASSES: Class[] = [
  { from: -Infinity, colour: '#5e3c99', label: 'Estimate more than 25% below the Stats SA figure' },
  { from: -0.25, colour: '#b2abd2', label: 'Estimate 10% to 25% below' },
  { from: -0.1, colour: '#f7f7f7', label: 'Within 10% of the Stats SA figure' },
  { from: 0.1, colour: '#fdb863', label: 'Estimate 10% to 25% above' },
  { from: 0.25, colour: '#d95f02', label: 'Estimate more than 25% above the Stats SA figure' },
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
  /** The colour of one ward. A ward with nothing to show gets NO_DATA_COLOUR. */
  colourOf: (outline: OutlineProperties) => string
}

const colourIn = (classes: readonly Class[], value: number): string =>
  classes[classIndex(value, classes)]?.colour ?? NO_DATA_COLOUR

export function populationScale(wards: ReadonlyMap<string, Ward>): Scale {
  return {
    classes: POPULATION_CLASSES,
    colourOf: ({ ward_id: id, area_km2: area }) => {
      const ward = wards.get(id)
      return ward ? colourIn(POPULATION_CLASSES, ward.estimate / area) : NO_DATA_COLOUR
    },
  }
}

export function differenceScale(wards: ReadonlyMap<string, Ward>): Scale {
  return {
    classes: DIFFERENCE_CLASSES,
    colourOf: ({ ward_id: id }) => {
      const difference = wards.get(id)?.differencePct ?? null
      return difference === null ? NO_DATA_COLOUR : colourIn(DIFFERENCE_CLASSES, difference)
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
        properties: { ...feature.properties, fill: scale.colourOf(feature.properties) },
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

const oneDecimal = (value: number): string => {
  const [whole = '0', fraction = '0'] = value.toFixed(1).split('.')
  return `${count(Number(whole))}.${fraction}`
}

const figure = (value: number): string => (value < 100 ? oneDecimal(value) : count(Math.round(value)))

/** The number behind a ward's colour in the first view, with its interval (decision W2). */
export function densityText(ward: Ward, areaKm2: number): string {
  const per = (people: number) => figure(people / areaKm2)
  return (
    `Model estimate of people per km²: ${per(ward.estimate)} ` +
    `(90% interval: ${per(ward.low)} to ${per(ward.high)}), over ${figure(areaKm2)} km².`
  )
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
