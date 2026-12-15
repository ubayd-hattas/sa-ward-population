// Reads the national release (data/release/v0.9.0) and writes the three small JSON files the
// site is built from into web/public/data/ (decisions P22, P23, W13, W14, W17).
//
// It reads only the names in RELEASE_FILES. It refuses any path with a `private` or
// `release-private` part, any column or value that mentions "constrained" (W14), and any file
// whose columns differ from the frozen schema (P23). It never writes a release file to the site:
// wards.json and municipalities.json are the site's own compact copies.

import fs from 'node:fs'
import path from 'node:path'

export const DEFAULT_RELEASE_DIR = '../data/release/v0.9.0'

export const WARD_COLUMNS = [
  'ward_id',
  'boundary_year',
  'ward_number',
  'municipality_code',
  'municipality_name',
  'district_code',
  'province_code',
  'estimate_year',
  'estimate',
  'interval_low',
  'interval_high',
  'reference_population',
  'difference_pct',
  'settlement_type',
  'model_version',
  'kind',
]

export const MUNICIPAL_COLUMNS = [
  'municipality_code',
  'boundary_year',
  'municipality_name',
  'estimate_year',
  'estimate',
  'interval_low',
  'interval_high',
  'reference_population',
  'model_version',
  'kind',
]

export const PROVINCE_CODES = ['WC', 'EC', 'NC', 'FS', 'KZN', 'NW', 'GT', 'MP', 'LIM']

// The public file names, frozen by P23. The downloads page lists exactly these.
export const RELEASE_FILES = [
  'ward_estimates_2022.csv',
  'ward_estimates_2022.parquet',
  'municipality_estimates_2022.csv',
  'municipality_estimates_2022.parquet',
  'schema.json',
  'manifest.json',
  'LICENSE-DATA.md',
]
const MUNICIPAL_FILES = ['municipality_estimates_2022.csv', 'municipality_estimates_2022.parquet']

// The only manifest keys the site keeps. `withheld`, `inputs`, `runs` and the private file
// names stay behind: the withheld list names estimate_constrained (W14).
export const MANIFEST_KEYS = [
  'title',
  'release_version',
  'written',
  'git_commit',
  'disclaimer',
  'files',
  'municipal_published',
  'metrics',
]
const METRICS_KEYS = ['scheme', 'interval_coverage', 'municipal_summary']

export class PrepareDataError extends Error {
  constructor(message) {
    super(message)
    this.name = 'PrepareDataError'
  }
}

/** True when any part of the path is a folder or file called private or release-private. */
export function isPrivatePath(candidate) {
  return candidate
    .split(/[\\/]+/)
    .some((part) => ['private', 'release-private'].includes(part.toLowerCase()))
}

function assertNotPrivate(candidate, label) {
  if (isPrivatePath(candidate)) {
    throw new PrepareDataError(
      `${label} is under a private folder (${candidate}). The site reads data/release/ only (W14, P22).`,
    )
  }
}

/** Parse CSV text (RFC 4180: quoted fields, doubled quotes, CRLF or LF). Returns a list of rows. */
export function parseCsv(text) {
  const rows = []
  let row = []
  let field = ''
  let quoted = false
  let i = 0
  const body = text.charCodeAt(0) === 0xfeff ? text.slice(1) : text
  while (i < body.length) {
    const ch = body[i]
    if (quoted) {
      if (ch === '"') {
        if (body[i + 1] === '"') {
          field += '"'
          i += 2
          continue
        }
        quoted = false
      } else {
        field += ch
      }
    } else if (ch === '"') {
      quoted = true
    } else if (ch === ',') {
      row.push(field)
      field = ''
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && body[i + 1] === '\n') i += 1
      row.push(field)
      rows.push(row)
      row = []
      field = ''
    } else {
      field += ch
    }
    i += 1
  }
  if (quoted) throw new PrepareDataError('CSV ends inside a quoted field.')
  if (field !== '' || row.length > 0) {
    row.push(field)
    rows.push(row)
  }
  return rows
}

function readTable(file, columns, label) {
  const rows = parseCsv(fs.readFileSync(file, 'utf-8'))
  const [header, ...body] = rows
  if (!header) throw new PrepareDataError(`${label} is empty.`)
  if (header.some((name) => /constrained/i.test(name))) {
    throw new PrepareDataError(`${label} has a column that mentions "constrained" (W14).`)
  }
  if (JSON.stringify(header) !== JSON.stringify(columns)) {
    throw new PrepareDataError(
      `${label} columns are not the frozen ones (P23). Found: ${header.join(',')}.`,
    )
  }
  return body.map((cells, index) => {
    if (cells.length !== columns.length) {
      throw new PrepareDataError(`${label} row ${index + 2} has ${cells.length} fields.`)
    }
    return Object.fromEntries(columns.map((name, c) => [name, cells[c]]))
  })
}

function whole(value, label, minimum = 0) {
  if (!/^\d+$/.test(value) || Number(value) < minimum) {
    throw new PrepareDataError(`${label} is not a whole number of ${minimum} or more: "${value}".`)
  }
  return Number(value)
}

function checkEstimate(row, label) {
  const estimate = whole(row.estimate, `${label} estimate`)
  const low = whole(row.interval_low, `${label} interval_low`, 1)
  const high = whole(row.interval_high, `${label} interval_high`)
  const reference = whole(row.reference_population, `${label} reference_population`)
  if (!(low <= estimate && estimate <= high)) {
    throw new PrepareDataError(`${label}: the estimate is outside its own interval.`)
  }
  if (row.kind !== 'model_estimate') {
    throw new PrepareDataError(`${label}: kind is "${row.kind}", not model_estimate.`)
  }
  if (row.estimate_year !== '2022') throw new PrepareDataError(`${label}: estimate_year is not 2022.`)
  return { estimate, low, high, reference }
}

function isRecord(value) {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function readManifest(file) {
  let parsed
  try {
    parsed = JSON.parse(fs.readFileSync(file, 'utf-8'))
  } catch (error) {
    throw new PrepareDataError(`manifest.json is not valid JSON: ${error.message}`)
  }
  if (!isRecord(parsed)) throw new PrepareDataError('manifest.json: the top level is not an object.')
  for (const key of ['release_version', 'written', 'disclaimer']) {
    if (typeof parsed[key] !== 'string' || parsed[key].trim() === '') {
      throw new PrepareDataError(`manifest.json has no text in "${key}".`)
    }
  }
  if (typeof parsed.municipal_published !== 'boolean') {
    throw new PrepareDataError('manifest.json: municipal_published is not true or false.')
  }
  if (!isRecord(parsed.files)) throw new PrepareDataError('manifest.json: files is not an object.')
  for (const name of RELEASE_FILES.filter((n) => n !== 'manifest.json')) {
    const hash = parsed.files[name]
    const needed = parsed.municipal_published || !MUNICIPAL_FILES.includes(name)
    if (needed && !/^[0-9a-f]{64}$/.test(String(hash))) {
      throw new PrepareDataError(`manifest.json files has no SHA-256 for ${name}.`)
    }
  }
  if (!isRecord(parsed.metrics)) throw new PrepareDataError('manifest.json: metrics is not an object.')
  const hasSummary = 'municipal_summary' in parsed.metrics
  if (parsed.municipal_published !== hasSummary) {
    throw new PrepareDataError(
      'manifest.json: municipal_published and metrics.municipal_summary disagree (W17).',
    )
  }
  const kept = Object.fromEntries(MANIFEST_KEYS.filter((k) => k in parsed).map((k) => [k, parsed[k]]))
  kept.metrics = Object.fromEntries(METRICS_KEYS.filter((k) => k in parsed.metrics).map((k) => [k, parsed.metrics[k]]))
  kept.files = Object.fromEntries(
    RELEASE_FILES.filter((n) => n in parsed.files).map((n) => [n, parsed.files[n]]),
  )
  if (/constrained/i.test(JSON.stringify(kept))) {
    throw new PrepareDataError('The manifest copy mentions "constrained" (W14).')
  }
  return kept
}

/** Build the site data from a release folder. Returns { manifest, wards, municipalities }. */
export function buildSiteData(sourceDir) {
  const resolved = path.resolve(sourceDir)
  assertNotPrivate(sourceDir, 'The data folder')
  assertNotPrivate(resolved, 'The data folder')
  if (!fs.existsSync(resolved) || !fs.statSync(resolved).isDirectory()) {
    throw new PrepareDataError(
      `No release folder at ${resolved}. Set NATIONAL_RELEASE_DIR to a release folder such as ` +
        'data/release/v0.9.0, or set PILOT_USE_FIXTURE=1 for the synthetic fixture.',
    )
  }
  assertNotPrivate(fs.realpathSync(resolved), 'The data folder')

  const need = (name) => {
    const file = path.join(resolved, name)
    if (!fs.existsSync(file)) throw new PrepareDataError(`Missing ${name} in ${resolved}.`)
    assertNotPrivate(fs.realpathSync(file), name)
    return file
  }
  const manifest = readManifest(need('manifest.json'))
  const published = manifest.municipal_published

  const wardRows = readTable(need('ward_estimates_2022.csv'), WARD_COLUMNS, 'ward_estimates_2022.csv')
  if (wardRows.length === 0) throw new PrepareDataError('ward_estimates_2022.csv has no rows.')
  const seen = new Set()
  const municipalities = {}
  const wards = wardRows.map((row, index) => {
    const label = `ward row ${index + 2}`
    if (!/^\d{8}$/.test(row.ward_id)) throw new PrepareDataError(`${label}: ward_id is not 8 digits.`)
    if (seen.has(row.ward_id)) throw new PrepareDataError(`${label}: ward_id ${row.ward_id} repeats.`)
    seen.add(row.ward_id)
    if (!PROVINCE_CODES.includes(row.province_code)) {
      throw new PrepareDataError(`${label}: unknown province_code "${row.province_code}".`)
    }
    if (row.boundary_year !== '2020') throw new PrepareDataError(`${label}: boundary_year is not 2020.`)
    const n = checkEstimate(row, label)
    let difference = null
    if (row.difference_pct !== '') {
      difference = Number(row.difference_pct)
      if (!Number.isFinite(difference)) throw new PrepareDataError(`${label}: difference_pct is not a number.`)
    }
    municipalities[row.municipality_code] = row.municipality_name
    // settlement_type is left out on purpose: the ward card is the same for every ward (W3).
    return [
      row.ward_id,
      row.ward_number,
      row.municipality_code,
      row.district_code,
      row.province_code,
      n.estimate,
      n.low,
      n.high,
      n.reference,
      difference,
    ]
  })
  wards.sort((a, b) => (a[0] < b[0] ? -1 : 1))

  let municipal = null
  if (published) {
    const rows = readTable(
      need('municipality_estimates_2022.csv'),
      MUNICIPAL_COLUMNS,
      'municipality_estimates_2022.csv',
    )
    if (rows.length === 0) throw new PrepareDataError('municipality_estimates_2022.csv has no rows.')
    const codes = new Set()
    municipal = rows.map((row, index) => {
      const label = `municipal row ${index + 2}`
      if (codes.has(row.municipality_code)) throw new PrepareDataError(`${label}: code repeats.`)
      codes.add(row.municipality_code)
      const n = checkEstimate(row, label)
      return [row.municipality_code, row.municipality_name, n.estimate, n.low, n.high, n.reference]
    })
    municipal.sort((a, b) => (a[0] < b[0] ? -1 : 1))
  } else {
    for (const name of MUNICIPAL_FILES) {
      if (fs.existsSync(path.join(resolved, name))) {
        throw new PrepareDataError(`${name} is present but the manifest says the municipal files are withheld (W17).`)
      }
    }
  }

  return {
    manifest,
    wards: {
      release_version: manifest.release_version,
      columns: [
        'ward_id',
        'ward_number',
        'municipality_code',
        'district_code',
        'province_code',
        'estimate',
        'interval_low',
        'interval_high',
        'reference_population',
        'difference_pct',
      ],
      municipalities,
      rows: wards,
    },
    municipalities: municipal
      ? {
          release_version: manifest.release_version,
          columns: [
            'municipality_code',
            'municipality_name',
            'estimate',
            'interval_low',
            'interval_high',
            'reference_population',
          ],
          rows: municipal,
        }
      : null,
  }
}

/** Write the site data into destDir (emptied first). Returns the folder the data came from. */
export function prepareSiteData({ sourceDir, fixtureDir, destDir, useFixture }) {
  const chosen = useFixture ? fixtureDir : sourceDir
  const data = buildSiteData(chosen)
  fs.rmSync(destDir, { recursive: true, force: true })
  fs.mkdirSync(destDir, { recursive: true })
  const write = (name, value) =>
    fs.writeFileSync(path.join(destDir, name), JSON.stringify(value) + '\n', 'utf-8')
  write('manifest.json', data.manifest)
  write('wards.json', data.wards)
  if (data.municipalities) write('municipalities.json', data.municipalities)
  return path.resolve(chosen)
}
