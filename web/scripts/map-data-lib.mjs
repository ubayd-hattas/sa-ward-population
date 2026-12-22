// The public ward map's files (decisions L10, W12, P25): checks them, and copies them into
// web/public/. The same checks run again on the built out/ folder (check-out-lib.mjs).
//
// The input folder is written by `uv run python -m wardpop.ingest.outlines`. It holds one
// simplified outline file per province and an index, and nothing private.

import fs from 'node:fs'
import path from 'node:path'

export const PROVINCE_CODES = ['WC', 'EC', 'NC', 'FS', 'KZN', 'NW', 'GT', 'MP', 'LIM']
export const DEFAULT_MAP_DIR = '../data/public-map'
export const OUTLINES_FOLDER = 'outlines'
export const INDEX_FILE = 'index.json'
export const WORKER_FOLDER = 'map-worker'
export const WORKER_FILE = 'maplibre-gl-worker.mjs'
/** The only geometry files the site may hold, as paths from its root. */
export const OUTLINE_PATHS = PROVINCE_CODES.map((code) => `${OUTLINES_FOLDER}/${code}.geojson`)
export const INDEX_PATH = `${OUTLINES_FOLDER}/${INDEX_FILE}`
export const WORKER_PATH = `${WORKER_FOLDER}/${WORKER_FILE}`

// The outlines must be the simplified ones: at least this tolerance, at most this size and at
// most four decimals. An unsimplified MDB file fails all three.
const MIN_TOLERANCE_M = 250
const MAX_FILE_BYTES = 750_000
const MAX_DECIMALS = 4
const SOUTH_AFRICA = { west: 16, south: -35.5, east: 33.5, north: -22 }

const INDEX_KEYS = ['title', 'credit', 'notice', 'source', 'boundary_year', 'tolerance_m', 'provinces']
const ENTRY_KEYS = ['province', 'file', 'wards', 'bytes', 'bounds']
const FILE_KEYS = ['type', 'name', 'credit', 'notice', 'source', 'province', 'tolerance_m', 'features']
const FEATURE_KEYS = ['type', 'properties', 'geometry']
const PROPERTY_KEYS = ['ward_id', 'boundary_year', 'area_km2']
const GEOMETRY_KEYS = ['type', 'coordinates']

export class MapFilesError extends Error {
  constructor(message) {
    super(message)
    this.name = 'MapFilesError'
  }
}

// Every text in the files is one of these, so a file cannot carry a private note along.
const CREDIT = 'Ward boundaries: Municipal Demarcation Board, 2020 delimitation. Simplified for display.'
const SOURCE = 'https://dataportal-mdb-sa.opendata.arcgis.com/'
const NOTICES = [
  'Made from Municipal Demarcation Board (MDB) ward boundaries and changed: simplified, rounded and split by province. Not a product of MDB, which has not endorsed this project. MDB is the producer and custodian of the original data. Not for sale or commercial use. Not for measuring or for deciding which ward a place is in.',
  'SYNTHETIC TEST FIXTURE: invented squares, not real wards.',
]
const TITLES = [
  'Simplified ward outlines, 2020 wards, one file per province',
  'SYNTHETIC TEST FIXTURE: invented outlines, one file per province',
]
const NAME_STEMS = ['ward_outlines_2020_simplified', 'synthetic_ward_outlines_2020']

const isObject = (value) => typeof value === 'object' && value !== null && !Array.isArray(value)

/** The keys `value` has beyond or short of `keys`, as text, or '' when they are the same. */
function keyFault(value, keys) {
  if (!isObject(value)) return 'is not an object'
  const extra = Object.keys(value).filter((key) => !keys.includes(key))
  const missing = keys.filter((key) => !(key in value))
  if (extra.length > 0) return `has an extra key: ${extra.join(', ')}`
  if (missing.length > 0) return `has no ${missing.join(', ')}`
  return ''
}

function creditFault(value) {
  if (value.credit !== CREDIT) return 'does not credit the Municipal Demarcation Board in the agreed words'
  if (value.source !== SOURCE) return 'has another source link'
  if (!NOTICES.includes(value.notice)) return 'has a notice that is not one of the known texts'
  return ''
}

const decimals = (n) => (String(n).split('.')[1] ?? '').length

/** The first fault in a nested coordinates list, or ''. */
function coordinateFault(value) {
  if (!Array.isArray(value) || value.length === 0) return 'has an empty coordinates list'
  if (typeof value[0] !== 'number') {
    for (const part of value) {
      const fault = coordinateFault(part)
      if (fault) return fault
    }
    return ''
  }
  const [lon, lat] = value
  if (value.length !== 2 || !Number.isFinite(lon) || !Number.isFinite(lat)) return 'has a bad point'
  if (lon < SOUTH_AFRICA.west || lon > SOUTH_AFRICA.east || lat < SOUTH_AFRICA.south || lat > SOUTH_AFRICA.north) {
    return 'has a point outside South Africa'
  }
  if (decimals(lon) > MAX_DECIMALS || decimals(lat) > MAX_DECIMALS) {
    return `has a point with more than ${MAX_DECIMALS} decimals, so it is not the simplified outline`
  }
  return ''
}

function featureFault(feature) {
  const shape = keyFault(feature, FEATURE_KEYS)
  if (shape) return `a feature ${shape}`
  const props = keyFault(feature.properties, PROPERTY_KEYS)
  if (props) return `a ward's properties: ${props}`
  const { ward_id: id, boundary_year: year, area_km2: area } = feature.properties
  if (typeof id !== 'string' || !/^\d{8}$/.test(id)) return 'a ward_id is not 8 digits of text'
  if (year !== 2020) return `ward ${id} is not on 2020 boundaries`
  if (!Number.isFinite(area) || area <= 0) return `ward ${id} has no area above 0`
  const geometry = keyFault(feature.geometry, GEOMETRY_KEYS)
  if (geometry) return `ward ${id}: its geometry ${geometry}`
  if (!['Polygon', 'MultiPolygon'].includes(feature.geometry.type)) {
    return `ward ${id} is not a polygon`
  }
  const points = coordinateFault(feature.geometry.coordinates)
  return points ? `ward ${id} ${points}` : ''
}

/**
 * The faults in the parsed index and province collections, one line each. An empty list means
 * they fit. `collections` maps a province code to { data, bytes }. `provinceOf` maps every ward
 * id on the site to its province code: the outlines must cover exactly those wards, each in its
 * own province's file.
 */
export function checkOutlines(index, collections, provinceOf) {
  const shape = keyFault(index, INDEX_KEYS)
  if (shape) return [`the outline index ${shape}`]
  if (creditFault(index)) return [`the outline index ${creditFault(index)}`]
  if (!TITLES.includes(index.title)) return ['the outline index has an unknown title']
  if (!(index.tolerance_m >= MIN_TOLERANCE_M)) return [`the outline index says ${index.tolerance_m} m, below ${MIN_TOLERANCE_M} m`]
  if (index.boundary_year !== 2020 || !Array.isArray(index.provinces)) {
    return ['the outline index is not on 2020 wards or has no provinces list']
  }
  const listed = index.provinces.map((entry) => entry?.province)
  if (JSON.stringify(listed) !== JSON.stringify(PROVINCE_CODES)) {
    return [`the outline index lists ${listed.join(', ')}, not the nine provinces in order`]
  }
  const faults = []
  const seen = new Set()
  for (const entry of index.provinces) {
    const code = entry.province
    const { data, bytes } = collections[code] ?? {}
    const entryFault = keyFault(entry, ENTRY_KEYS)
    if (entryFault || entry.file !== `${code}.geojson` || !Array.isArray(entry.bounds) || entry.bounds.length !== 4 || !entry.bounds.every(Number.isFinite)) {
      faults.push(`${code}: the index entry ${entryFault || 'has a bad file name or bounds'}`)
      continue
    }
    const fileFault = keyFault(data, FILE_KEYS)
    if (fileFault) {
      faults.push(`${code}: the outline file ${fileFault}`)
      continue
    }
    if (creditFault(data)) faults.push(`${code}: the outline file ${creditFault(data)}`)
    if (data.type !== 'FeatureCollection' || data.province !== code || !Array.isArray(data.features)) {
      faults.push(`${code}: the outline file is not this province's FeatureCollection`)
      continue
    }
    if (!NAME_STEMS.some((stem) => data.name === `${stem}_${code}`)) {
      faults.push(`${code}: the outline file has an unknown name`)
    }
    if (!(data.tolerance_m >= MIN_TOLERANCE_M)) {
      faults.push(`${code}: simplified at ${data.tolerance_m} m, below ${MIN_TOLERANCE_M} m`)
    }
    if (bytes > MAX_FILE_BYTES) faults.push(`${code}: ${bytes} bytes, above ${MAX_FILE_BYTES}`)
    if (bytes !== entry.bytes) faults.push(`${code}: ${bytes} bytes, the index says ${entry.bytes}`)
    if (data.features.length === 0 || data.features.length !== entry.wards) {
      faults.push(`${code}: ${data.features.length} outlines, the index says ${entry.wards}`)
    }
    for (const feature of data.features) {
      let fault = featureFault(feature)
      const id = feature?.properties?.ward_id
      if (!fault && seen.has(id)) fault = `ward ${id} appears twice`
      if (!fault && !provinceOf.has(id)) fault = `ward ${id} is not a ward on the site`
      if (!fault && provinceOf.get(id) !== code) fault = `ward ${id} belongs to ${provinceOf.get(id)}`
      if (fault) {
        faults.push(`${code}: ${fault}`)
        break
      }
      seen.add(id)
    }
  }
  if (faults.length === 0 && seen.size !== provinceOf.size) {
    const missing = [...provinceOf.keys()].filter((id) => !seen.has(id))
    faults.push(`${missing.length} wards have no outline, for example ${missing[0]}`)
  }
  return faults
}

/** Ward id to province code, from the site's ward index (data/wards.json). */
export function readProvinceOf(wardsFile) {
  const index = JSON.parse(fs.readFileSync(wardsFile, 'utf-8'))
  if (!Array.isArray(index?.rows)) throw new MapFilesError('the site ward index has no rows')
  return new Map(index.rows.map((row) => [row[0], row[4]]))
}

/** The faults in an outlines folder on disk: its file list, then everything in the files. */
export function checkOutlineFolder(folder, wardsFile) {
  const expected = [...PROVINCE_CODES.map((code) => `${code}.geojson`), INDEX_FILE].sort()
  if (!fs.existsSync(folder)) return [`${folder} does not exist`]
  const found = fs.readdirSync(folder).sort()
  if (JSON.stringify(found) !== JSON.stringify(expected)) {
    return [`${OUTLINES_FOLDER}/ should hold exactly ${expected.join(', ')}, found: ${found.join(', ') || 'nothing'}`]
  }
  try {
    const read = (name) => fs.readFileSync(path.join(folder, name), 'utf-8')
    const collections = Object.fromEntries(
      PROVINCE_CODES.map((code) => {
        const text = read(`${code}.geojson`)
        const data = JSON.parse(text)
        // A repeated key would hide its first value from every check on the parsed file.
        const shapes = text.match(/"coordinates"/g)?.length ?? 0
        if (Array.isArray(data?.features) && shapes !== data.features.length) {
          throw new MapFilesError(`${code}.geojson has ${shapes} shapes for ${data.features.length} wards`)
        }
        return [code, { data, bytes: Buffer.byteLength(text) }]
      }),
    )
    return checkOutlines(JSON.parse(read(INDEX_FILE)), collections, readProvinceOf(wardsFile))
  } catch (error) {
    return [`${OUTLINES_FOLDER}/ could not be read: ${error.message}`]
  }
}

/**
 * Copy the outline files and MapLibre's drawing worker into `publicDir` (web/public), after the
 * checks pass. Returns the folder the outlines came from.
 */
export function prepareMap({ sourceDir, publicDir, wardsFile, workerSource }) {
  const resolved = path.resolve(sourceDir)
  if (!fs.existsSync(resolved)) {
    throw new MapFilesError(
      `No map folder at ${resolved}. Run uv run python -m wardpop.ingest.outlines, or set ` +
        'PUBLIC_MAP_DIR to its output, or PILOT_USE_FIXTURE=1 for the synthetic fixture.',
    )
  }
  for (const folder of [resolved, fs.realpathSync(resolved)]) {
    if (/^(private|private-map|release-private)$/i.test(path.basename(folder))) {
      throw new MapFilesError(`Refusing to read the map from ${folder}: it is a private folder.`)
    }
  }
  const outlines = path.join(resolved, OUTLINES_FOLDER)
  const faults = checkOutlineFolder(outlines, wardsFile)
  if (faults.length > 0) throw new MapFilesError(faults.join('; '))
  if (!fs.existsSync(workerSource)) {
    throw new MapFilesError(`${workerSource} is missing. Run npm ci.`)
  }
  for (const folder of [OUTLINES_FOLDER, WORKER_FOLDER]) {
    fs.rmSync(path.join(publicDir, folder), { recursive: true, force: true })
    fs.mkdirSync(path.join(publicDir, folder), { recursive: true })
  }
  for (const relative of [...OUTLINE_PATHS, INDEX_PATH]) {
    fs.copyFileSync(path.join(resolved, relative), path.join(publicDir, relative))
  }
  // MapLibre draws in a web worker. The bundler cannot place that file, so it is served beside
  // the pages, from the same origin.
  fs.copyFileSync(workerSource, path.join(publicDir, WORKER_PATH))
  return resolved
}
