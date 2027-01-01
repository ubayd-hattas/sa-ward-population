// The 2026-ward product (decisions M30, W24). Reads its release folder, checks it against
// docs/notes/new-wards-files.md and writes the files the /new-wards/ page reads and links to.
// Behind NEW_WARDS=1: without it nothing is written and leftovers are deleted.

import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { PROVINCE_CODES, PrepareDataError, parseCsv } from './prepare-site-data-lib.mjs'

export const DEFAULT_NEW_WARDS_DIR = '../data/release/new-wards-v0.1.0'
export const NEW_WARDS_FOLDER = 'new-wards'
export const NEW_WARDS_JSON = 'new-wards.json'
export const REAL_ROWS = 4485

export const WARD_FILE = 'new_wards_2022.csv'
export const SOURCE_FILE = 'new_wards_sources.csv'
export const CSV_FILES = [WARD_FILE, SOURCE_FILE]
export const README_FILE = 'README.txt'

export const WARD_CSV_COLUMNS = [
  'ward_id', 'boundary_year', 'ward_number', 'municipality_code', 'municipality_name', 'province_code',
  'carried_2022', 'carried_low', 'carried_high', 'basis', 'very_uncertain',
  'model_estimate', 'model_low', 'model_high', 'model_note',
]
export const SOURCE_CSV_COLUMNS = ['ward_id_2026', 'ward_id_2020', 'share_of_old_ward', 'people']

// The compact JSON holds the same columns, less boundary_year (every row is 2026).
export const JSON_KEYS = ['version', 'created_utc', 'weak_province_coverage', 'small_wards', 'columns', 'rows', 'source_columns', 'sources']
export const JSON_COLUMNS = WARD_CSV_COLUMNS.filter((name) => name !== 'boundary_year')

const BASES = ['unchanged', 'moved_whole', 'split']
const MODEL_NOTES = ['not_run', 'spans_folds', 'withheld']

function fail(message) {
  throw new PrepareDataError(message)
}

const isRecord = (value) => typeof value === 'object' && value !== null && !Array.isArray(value)

function readManifest(text) {
  let parsed
  try {
    parsed = JSON.parse(text)
  } catch (error) {
    fail(`new-wards manifest.json is not valid JSON: ${error.message}`)
  }
  if (!isRecord(parsed)) fail('new-wards manifest.json: the top level is not an object.')
  for (const key of ['version', 'created_utc']) {
    if (typeof parsed[key] !== 'string' || parsed[key].trim() === '') {
      fail(`new-wards manifest.json has no text in "${key}".`)
    }
  }
  if (!Number.isInteger(parsed.rows) || parsed.rows < 1) {
    fail('new-wards manifest.json: rows is not a whole number of 1 or more.')
  }
  if (!isRecord(parsed.files)) fail('new-wards manifest.json: files is not an object.')
  // The shape wardpop.newwards.release writes: files.<name> = { rows, sha256 }.
  for (const name of CSV_FILES) {
    const entry = parsed.files[name]
    if (!isRecord(entry) || !/^[0-9a-f]{64}$/.test(String(entry.sha256))) {
      fail(`new-wards manifest.json files has no SHA-256 for ${name}.`)
    }
    if (!Number.isInteger(entry.rows) || entry.rows < 0) {
      fail(`new-wards manifest.json files has no row count for ${name}.`)
    }
  }
  const weak = parsed.weak_provinces
  if (!Array.isArray(weak) || !weak.every((code) => PROVINCE_CODES.includes(code))) {
    fail('new-wards manifest.json: weak_provinces is not a list of province codes.')
  }
  const measured = parsed.weak_province_coverage
  if (
    !isRecord(measured) ||
    JSON.stringify(Object.keys(measured).sort()) !== JSON.stringify([...weak].sort()) ||
    !Object.values(measured).every((v) => typeof v === 'number' && v >= 0 && v < 0.8)
  ) {
    fail('new-wards manifest.json: weak_province_coverage has no share under 0.8 for each weak province.')
  }
  const small = parsed.small_wards
  const valid =
    small === null ||
    (isRecord(small) &&
      JSON.stringify(Object.keys(small)) === JSON.stringify(['under', 'coverage']) &&
      Number.isInteger(small.under) && small.under > 0 &&
      typeof small.coverage === 'number' && small.coverage >= 0 && small.coverage < 0.8)
  if (!valid) fail('new-wards manifest.json: small_wards is not null or a size and a share under 0.8.')
  return parsed
}

function table(bytes, columns, name) {
  const [header, ...body] = parseCsv(bytes.toString('utf-8'))
  if (!header || JSON.stringify(header) !== JSON.stringify(columns)) {
    fail(`${name} columns are not those of the contract. Found: ${header?.join(',') ?? 'nothing'}.`)
  }
  return body.map((cells, index) => {
    if (cells.length !== columns.length) fail(`${name} row ${index + 2} has ${cells.length} fields.`)
    return Object.fromEntries(columns.map((column, c) => [column, cells[c]]))
  })
}

function whole(value, label) {
  if (!/^\d+$/.test(value)) fail(`${label} is not a whole number: "${value}".`)
  return Number(value)
}

function wardId(value, label) {
  if (!/^\d{8}$/.test(value)) fail(`${label} is not 8 digits: "${value}".`)
  return value
}

/** The values of columns that are all filled, or null when all are empty. */
function together(row, names, label) {
  const filled = names.filter((name) => row[name] !== '')
  if (filled.length === 0) return null
  if (filled.length !== names.length) fail(`${label}: ${names.join(', ')} must be empty together.`)
  return names.map((name) => whole(row[name], `${label} ${name}`))
}

function wardRow(row, label) {
  const id = wardId(row.ward_id, `${label}: ward_id`)
  if (row.boundary_year !== '2026') fail(`${label}: boundary_year is not 2026.`)
  const number = whole(row.ward_number, `${label} ward_number`)
  if (number !== Number(id.slice(5))) fail(`${label}: ward_number is not digits 6 to 8 of ward_id.`)
  if (!/^[A-Z0-9]{2,8}$/.test(row.municipality_code)) {
    fail(`${label}: municipality_code is not a code: "${row.municipality_code}".`)
  }
  if (row.municipality_name.trim() === '') fail(`${label}: municipality_name is empty.`)
  if (!PROVINCE_CODES.includes(row.province_code)) {
    fail(`${label}: unknown province_code "${row.province_code}".`)
  }
  const carried = whole(row.carried_2022, `${label} carried_2022`)
  if (!BASES.includes(row.basis)) fail(`${label}: unknown basis "${row.basis}".`)
  if (row.very_uncertain !== 'true' && row.very_uncertain !== 'false') {
    fail(`${label}: very_uncertain is not true or false.`)
  }

  const range = together(row, ['carried_low', 'carried_high'], label)
  const needsRange = row.basis === 'split' && carried > 0
  if (needsRange && !range) fail(`${label}: a split ward with a figure above 0 has no range.`)
  if (!needsRange && range) fail(`${label}: only a split ward with a figure above 0 has a range.`)
  if (range && !(range[0] <= carried && carried <= range[1])) {
    fail(`${label}: the carried figure is outside its own range.`)
  }

  const model = together(row, ['model_estimate', 'model_low', 'model_high'], label)
  if (model) {
    if (row.model_note !== '') fail(`${label}: model_note is filled beside a model estimate.`)
    if (!(model[1] <= model[0] && model[0] <= model[2])) {
      fail(`${label}: the model estimate is outside its own interval.`)
    }
  } else if (!MODEL_NOTES.includes(row.model_note)) {
    fail(`${label}: no model estimate, so model_note must be one of ${MODEL_NOTES.join(', ')}.`)
  }

  return [
    id,
    number,
    row.municipality_code,
    row.municipality_name,
    row.province_code,
    carried,
    range?.[0] ?? null,
    range?.[1] ?? null,
    row.basis,
    row.very_uncertain === 'true',
    model?.[0] ?? null,
    model?.[1] ?? null,
    model?.[2] ?? null,
    row.model_note || null,
  ]
}

function sourceRow(row, label, wardIds) {
  const to = wardId(row.ward_id_2026, `${label}: ward_id_2026`)
  const from = wardId(row.ward_id_2020, `${label}: ward_id_2020`)
  if (!wardIds.has(to)) fail(`${label}: ward_id_2026 ${to} is not in ${WARD_FILE}.`)
  const share = Number(row.share_of_old_ward)
  if (!/^[01](\.\d{1,4})?$/.test(row.share_of_old_ward) || share > 1) {
    fail(`${label}: share_of_old_ward is not 0 to 1 with at most 4 decimals.`)
  }
  const people = whole(row.people, `${label} people`)
  if (people < 1) fail(`${label}: rows that round to 0 people are left out.`)
  return [to, from, share, people]
}

/**
 * Check a release folder. Returns the compact data and the two CSV files' bytes, or throws.
 * `expectedRows` is the number of 2026 wards, or null for the invented fixture.
 */
export function buildNewWards(sourceDir, expectedRows = REAL_ROWS) {
  const read = (name) => {
    const file = path.join(sourceDir, name)
    if (!fs.existsSync(file)) fail(`Missing ${name} in ${path.resolve(sourceDir)}.`)
    return fs.readFileSync(file)
  }
  const manifest = readManifest(read('manifest.json').toString('utf-8'))
  const bytes = Object.fromEntries(CSV_FILES.map((name) => [name, read(name)]))
  for (const name of CSV_FILES) {
    const hash = createHash('sha256').update(bytes[name]).digest('hex')
    if (hash !== manifest.files[name].sha256) fail(`${name} does not match its SHA-256 in the manifest.`)
  }

  const readme = read(README_FILE)
  if (createHash('sha256').update(readme).digest('hex') !== manifest.readme_sha256) {
    fail(`${README_FILE} does not match its SHA-256 in the manifest.`)
  }

  const wards = table(bytes[WARD_FILE], WARD_CSV_COLUMNS, WARD_FILE).map((row, i) =>
    wardRow(row, `${WARD_FILE} row ${i + 2}`),
  )
  if (wards.length !== manifest.rows) {
    fail(`${WARD_FILE} has ${wards.length} rows, the manifest says ${manifest.rows}.`)
  }
  if (expectedRows !== null && wards.length !== expectedRows) {
    fail(`${WARD_FILE} has ${wards.length} rows, not one for each of the ${expectedRows} wards.`)
  }
  // Strictly rising ids: unique, and sorted by code and never by size.
  wards.forEach((row, i) => {
    if (i > 0 && !(wards[i - 1][0] < row[0])) {
      fail(`${WARD_FILE} row ${i + 2}: ward_id repeats or is out of code order.`)
    }
  })

  const wardIds = new Set(wards.map((row) => row[0]))
  const sources = table(bytes[SOURCE_FILE], SOURCE_CSV_COLUMNS, SOURCE_FILE).map((row, i) =>
    sourceRow(row, `${SOURCE_FILE} row ${i + 2}`, wardIds),
  )
  sources.forEach((row, i) => {
    if (i > 0 && !(sources[i - 1][0] + sources[i - 1][1] < row[0] + row[1])) {
      fail(`${SOURCE_FILE} row ${i + 2}: the pair of wards repeats or is out of code order.`)
    }
  })

  // Rows of under 1 person are left out, so only a figure no rounding explains needs a source.
  const fed = new Set(sources.map((row) => row[0]))
  const unfed = wards.find((row) => row[5] >= 50 && !fed.has(row[0]))
  if (unfed) fail(`${SOURCE_FILE}: ward ${unfed[0]} has a figure and no 2020 ward feeding it.`)

  for (const [name, rows] of [[WARD_FILE, wards.length], [SOURCE_FILE, sources.length]]) {
    if (rows !== manifest.files[name].rows) {
      fail(`${name} has ${rows} rows, the manifest says ${manifest.files[name].rows} for it.`)
    }
  }

  return {
    data: {
      version: manifest.version,
      created_utc: manifest.created_utc,
      weak_province_coverage: manifest.weak_province_coverage,
      small_wards: manifest.small_wards,
      columns: JSON_COLUMNS,
      rows: wards,
      source_columns: SOURCE_CSV_COLUMNS,
      sources,
    },
    csv: bytes,
    readme,
  }
}

/**
 * Delete whatever an earlier build left in `destDir`, then, when `enabled`, write the compact
 * JSON, the two CSV files and their README there. Returns the folder read, or null when the flag is off.
 */
export function prepareNewWards({ enabled, useFixture, sourceDir, fixtureDir, destDir }) {
  fs.rmSync(destDir, { recursive: true, force: true })
  if (!enabled) return null
  const chosen = useFixture ? fixtureDir : sourceDir
  const { data, csv, readme } = buildNewWards(chosen, useFixture ? null : REAL_ROWS)
  fs.mkdirSync(destDir, { recursive: true })
  fs.writeFileSync(path.join(destDir, NEW_WARDS_JSON), JSON.stringify(data) + '\n', 'utf-8')
  for (const name of CSV_FILES) fs.writeFileSync(path.join(destDir, name), csv[name])
  fs.writeFileSync(path.join(destDir, README_FILE), readme)
  return path.resolve(chosen)
}
