// Checks a built out/ folder for anything private (decisions L10, P25, W14, P22, P23). Used by the
// postbuild step and by the tests, so both run the same rules.
//
// The national site names the release files on its downloads page and links to them on GitHub.
// It hosts none of them: no csv, parquet, schema or per-ward file may sit in out/. It does hold
// the map's files: exactly nine simplified outline files, their index and one worker script. Only
// the file types a build writes are allowed, and each of them is read.

import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import {
  CSV_FILES, JSON_COLUMNS, JSON_KEYS, NEW_WARDS_FOLDER, NEW_WARDS_JSON, README_FILE, SOURCE_CSV_COLUMNS,
  SOURCE_FILE, WARD_CSV_COLUMNS, WARD_FILE,
} from './new-wards-lib.mjs'
import { INDEX_PATH, OUTLINES_FOLDER, OUTLINE_PATHS, WORKER_FOLDER, WORKER_PATH, checkOutlineFolder } from './map-data-lib.mjs'

// The only file types allowed in out/, by exact extension. All of them are read as text. The nine
// outline files are the one addition, by exact path, and have their own checks.
const TEXT_FILE = /\.(html|json|txt|js|mjs|css)$/
// A JSON key, plain or escaped inside a script string (\"geometry\":).
const FORBIDDEN_KEY =
  /\\?"(geometry|coordinates|ward_code|ward_id|muni_code|muni_name|municipality_code|municipality_name)\\?"\s*:/i
// A list of numeric points, and one point in South Africa in either order (longitude 16 to 33,
// latitude -22 to -35). Both catch an outline pasted into a page or a script.
const COORDINATE_LIST = /coordinates\\?["']?\s*:\s*\[\s*\[\s*\[?\s*\[?\s*-?\d/i
const POINT =
  /[[,]\s*(?:(?:1[6-9]|2\d|3[0-3])\.\d{2,}\s*,\s*-(?:2[2-9]|3[0-5])\.\d{2,}|-(?:2[2-9]|3[0-5])\.\d{2,}\s*,\s*(?:1[6-9]|2\d|3[0-3])\.\d{2,})\s*[\],]/
// The same as well-known text, and as named coordinates.
const WKT = /\b(?:polygon|linestring|point)\s*(?:z\s*)?\(+\s*-?\d/i
const NAMED_POINT = /\b(?:lng|lon|longitude)\\?["']?\s*:\s*(?:1[6-9]|2\d|3[0-3])\.\d{2,}/i
// The private log error view (decision P25) must leave no trace in out/: no route, no data
// folder, no flag name, no banner text.
const PRIVATE_FOLDERS = [
  'private', 'release-private', 'private-map', 'residual-map', 'residuals', 'out-private', 'public-private',
]
const PRIVATE_TEXT = [
  [/NEXT_PUBLIC_PRIVATE_MAP/, 'mentions the private-map flag'],
  [/Private view:/, 'holds the private banner text'],
  [/private-map/, 'mentions the private-map data folder'],
  [/residual-map/, 'mentions the private residual route'],
  [/held-out log error/i, 'mentions the private log error view'],
  [/log_errors?\b/i, 'has a per-ward log error field'],
]
// The private constrained estimate (decision W14) appears nowhere: not in a file name, not in text.
const CONSTRAINED = /constrained/i
// One MapLibre method has the word in its name. Only that exact name is ignored.
const MAPLIBRE_METHOD = /\bgetConstrainedCamera\b/g
// Next copies MapLibre's files to _next/static/media/, and the worker is copied to map-worker/.
// They are only trusted when they are byte for byte the installed package's files.
const LIBRARY_DIST = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'node_modules', 'maplibre-gl', 'dist')
const LIBRARY_COPY = /^_next\/static\/media\/(maplibre-gl[a-z-]*)\.[^/]+\.mjs$/
// The private map's own table. `ward_estimates_2022` (the public file name) is allowed in prose.
const PRIVATE_WARD_TABLE = /ward_estimates(?!_2022)/i
// Release files the site only links to (a schema.json or manifest.json outside out/data is refused by the JSON rule below). They never sit in out/ (decision P23).
const RELEASE_FILE_NAME = /(^|\/)(ward_estimates_2022|municipality_estimates_2022)\.|(^|\/)api-static(\/|$)|LICENSE-DATA/i
// The site's own data: a manifest copy and a ward index, plus the municipal index when the
// manifest says municipal files are published (decision W17).
const BASE_DATA_FILES = ['data/manifest.json', 'data/wards.json']
const NOTICES_FILE = 'third-party-notices.txt'
const MUNICIPAL_DATA_FILE = 'data/municipalities.json'
// Every key and column the two indexes may have, so no other per-ward figure can ride along.
const INDEX_SHAPES = {
  'data/wards.json': {
    keys: ['release_version', 'columns', 'municipalities', 'rows'],
    columns: [
      'ward_id', 'ward_number', 'municipality_code', 'district_code', 'province_code',
      'estimate', 'interval_low', 'interval_high', 'reference_population', 'difference_pct',
    ],
  },
  [MUNICIPAL_DATA_FILE]: {
    keys: ['release_version', 'columns', 'rows'],
    columns: [
      'municipality_code', 'municipality_name', 'estimate', 'interval_low', 'interval_high',
      'reference_population',
    ],
  },
}
// The 2026-ward product (NEW_WARDS=1). Without the flag nothing in out/ may name it: not a file,
// a link or a word. "2026 elections" is ordinary copy, so the patterns are the product's own.
const NEW_WARDS_TRACE =
  /new[-_ ]?wards?\b|newwards|carried_(2022|low|high)|carried to the 2026|2026[- ]wards?\b|weak_province|very_uncertain|ward_id_20\d\d|de ?kadt/i
const NEW_WARDS_PAGE = 'new-wards/index.html'
const NEW_WARDS_DATA = `data/${NEW_WARDS_FOLDER}/${NEW_WARDS_JSON}`
const NEW_WARDS_README = `data/${NEW_WARDS_FOLDER}/${README_FILE}`
const NEW_WARDS_CSV = CSV_FILES.map((name) => `data/${NEW_WARDS_FOLDER}/${name}`)
const CSV_HEADERS = { [WARD_FILE]: WARD_CSV_COLUMNS, [SOURCE_FILE]: SOURCE_CSV_COLUMNS }
// The one non-HTML config file out/ may hold: Vercel reads response headers from it.
const HEADERS_FILE = 'vercel.json'
// Only headers are allowed in it, so it cannot add a rewrite, redirect or route to data.
const HEADERS_FILE_KEYS = ['headers']

/** A fault when the private-map flag is set, because a flagged build does not write to out/. */
export function flagFault(env) {
  return env.NEXT_PUBLIC_PRIVATE_MAP === undefined || env.NEXT_PUBLIC_PRIVATE_MAP === ''
    ? null
    : 'NEXT_PUBLIC_PRIVATE_MAP is set, so this build did not write out/ and out/ may be stale. ' +
        'Unset it for the public build.'
}

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name)
    return entry.isDirectory() ? walk(full) : [full]
  })
}

/** Whether an out/ file is an unchanged copy of one of MapLibre's own files. */
function isLibraryCopy(file, relative) {
  const name = relative === WORKER_PATH ? path.posix.basename(WORKER_PATH) : `${LIBRARY_COPY.exec(relative)?.[1]}.mjs`
  const original = path.join(LIBRARY_DIST, name)
  return fs.existsSync(original) && fs.readFileSync(original).equals(fs.readFileSync(file))
}

const isObject = (value) => typeof value === 'object' && value !== null && !Array.isArray(value)

function checkHeadersFile(file) {
  let parsed
  try {
    parsed = JSON.parse(fs.readFileSync(file, 'utf-8'))
  } catch {
    return [`${HEADERS_FILE}: is not valid JSON`]
  }
  if (!isObject(parsed)) return [`${HEADERS_FILE}: top level is not an object`]
  const extra = Object.keys(parsed).filter((key) => !HEADERS_FILE_KEYS.includes(key))
  if (extra.length > 0) return [`${HEADERS_FILE}: has keys other than headers: ${extra.join(', ')}`]
  const rules = parsed.headers
  if (!Array.isArray(rules)) return [`${HEADERS_FILE}: headers is not a list`]
  const errors = []
  for (const [i, rule] of rules.entries()) {
    const valid =
      isObject(rule) &&
      Object.keys(rule).every((key) => key === 'source' || key === 'headers') &&
      typeof rule.source === 'string' &&
      Array.isArray(rule.headers) &&
      rule.headers.every(
        (pair) => isObject(pair) && typeof pair.key === 'string' && typeof pair.value === 'string',
      )
    if (!valid) errors.push(`${HEADERS_FILE}: headers[${i}] is not {source, headers: [{key, value}]}`)
  }
  return errors
}

/** Faults in one of the site's two index files: its keys, its columns and the width of its rows. */
function checkIndexFile(file, relative) {
  const { keys, columns } = INDEX_SHAPES[relative]
  let parsed
  try {
    parsed = JSON.parse(fs.readFileSync(file, 'utf-8'))
  } catch {
    return [`${relative}: is not valid JSON`]
  }
  if (!isObject(parsed) || JSON.stringify(Object.keys(parsed)) !== JSON.stringify(keys)) {
    return [`${relative}: its keys are not exactly ${keys.join(', ')}`]
  }
  if (JSON.stringify(parsed.columns) !== JSON.stringify(columns)) {
    return [`${relative}: its columns are not exactly ${columns.join(', ')}`]
  }
  if (!Array.isArray(parsed.rows) || !parsed.rows.every((row) => Array.isArray(row) && row.length === columns.length)) {
    return [`${relative}: a row does not have ${columns.length} values`]
  }
  return []
}

/** Faults in one of the 2026-ward data files of a flagged build. */
function checkNewWardsFile(file, relative) {
  if (NEW_WARDS_CSV.includes(relative)) {
    const columns = CSV_HEADERS[path.posix.basename(relative)].join(',')
    const header = fs.readFileSync(file, 'utf-8').split(/\r?\n/, 1)[0]
    return header === columns ? [] : [`${relative}: its columns are not exactly ${columns}`]
  }
  let parsed
  try {
    parsed = JSON.parse(fs.readFileSync(file, 'utf-8'))
  } catch {
    return [`${relative}: is not valid JSON`]
  }
  const shaped =
    isObject(parsed) &&
    JSON.stringify(Object.keys(parsed)) === JSON.stringify(JSON_KEYS) &&
    JSON.stringify(parsed.columns) === JSON.stringify(JSON_COLUMNS)
  return shaped ? [] : [`${relative}: its keys or columns are not the expected ones`]
}

/**
 * One line per fault found under `outDir`. An empty list means the folder is clean.
 * `newWards` is true for a build with NEW_WARDS=1.
 */
export function checkOut(outDir, { newWards = false } = {}) {
  if (!fs.existsSync(outDir)) return [`${outDir} does not exist. Run the build first.`]
  const errors = []
  const files = walk(outDir)
  const dataFiles = []
  for (const file of files) {
    const relative = path.relative(outDir, file).replaceAll('\\', '/')
    if (PRIVATE_WARD_TABLE.test(relative)) errors.push(`${relative}: file name says ward_estimates`)
    if (CONSTRAINED.test(relative)) errors.push(`${relative}: file name says constrained`)
    if (RELEASE_FILE_NAME.test(relative)) {
      errors.push(`${relative}: a release file is not hosted here`)
    }
    if (/ward_residuals/i.test(relative)) errors.push(`${relative}: file name says ward_residuals`)
    const parts = relative.split('/')
    if (parts.some((part) => PRIVATE_FOLDERS.includes(part.toLowerCase()))) {
      errors.push(`${relative}: path has a private part`)
    }
    const isOutline = OUTLINE_PATHS.includes(relative)
    const isNewWardsCsv = newWards && NEW_WARDS_CSV.includes(relative)
    if (!TEXT_FILE.test(relative) && !isOutline && !isNewWardsCsv) {
      errors.push(`${relative}: file type is not allowed in out/`)
    }
    if (parts[0] === WORKER_FOLDER && relative !== WORKER_PATH) {
      errors.push(`${relative}: only ${WORKER_PATH} is allowed in ${WORKER_FOLDER}/`)
    }
    if (relative.startsWith('data/')) dataFiles.push(relative)
    if (relative in INDEX_SHAPES) errors.push(...checkIndexFile(file, relative))
    if (newWards && (relative === NEW_WARDS_DATA || isNewWardsCsv)) {
      errors.push(...checkNewWardsFile(file, relative))
    }
    if (!newWards && NEW_WARDS_TRACE.test(relative)) {
      errors.push(`${relative}: file name belongs to the 2026-ward product, and NEW_WARDS is off`)
    }
    if (/vercel\.json$/i.test(relative)) {
      if (relative !== HEADERS_FILE) errors.push(`${relative}: only out/${HEADERS_FILE} is allowed`)
      else errors.push(...checkHeadersFile(file))
    } else if (/\.json$/i.test(relative) && !relative.startsWith('data/') && relative !== INDEX_PATH) {
      errors.push(`${relative}: no JSON file is allowed outside out/data except ${HEADERS_FILE} and ${INDEX_PATH}`)
    }
    const libraryCopy = isLibraryCopy(file, relative)
    if (relative === WORKER_PATH && !libraryCopy) {
      errors.push(`${relative}: is not the installed maplibre-gl worker`)
    }
    if ((TEXT_FILE.test(relative) || /\.csv$/i.test(relative)) && !libraryCopy) {
      const text = fs.readFileSync(file, 'utf-8')
      const trace = newWards ? null : text.match(NEW_WARDS_TRACE)
      if (trace) {
        errors.push(`${relative}: mentions "${trace[0]}" of the 2026-ward product, and NEW_WARDS is off`)
      }
      const key = text.match(FORBIDDEN_KEY)
      if (key) errors.push(`${relative}: has a ${key[1]} key`)
      if (COORDINATE_LIST.test(text)) errors.push(`${relative}: has a list of coordinates`)
      if (WKT.test(text) || NAMED_POINT.test(text)) errors.push(`${relative}: has a geometry written as text`)
      // The index holds each province's bounding box. Its shape is checked with the outline files.
      if (relative !== INDEX_PATH && POINT.test(text)) errors.push(`${relative}: has a point in South Africa`)
      if (PRIVATE_WARD_TABLE.test(text)) errors.push(`${relative}: mentions ward_estimates`)
      if (CONSTRAINED.test(text.replace(MAPLIBRE_METHOD, ''))) errors.push(`${relative}: mentions constrained`)
      if (/release-private/i.test(text)) errors.push(`${relative}: mentions release-private`)
      if (/ward_residuals/i.test(text)) errors.push(`${relative}: mentions ward_residuals`)
      for (const [pattern, why] of PRIVATE_TEXT) {
        if (pattern.test(text)) errors.push(`${relative}: ${why}`)
      }
    }
  }
  if (!files.some((file) => path.relative(outDir, file).replaceAll('\\', '/') === WORKER_PATH)) {
    errors.push(`${WORKER_PATH} is missing from out/, so the map cannot draw`)
  }
  // The outline files are data, so they are parsed and checked, not searched for words.
  errors.push(...checkOutlineFolder(path.join(outDir, OUTLINES_FOLDER), path.join(outDir, 'data', 'wards.json')))
  const hasHeadersFile = files.some(
    (file) => path.relative(outDir, file).replaceAll('\\', '/') === HEADERS_FILE,
  )
  if (!hasHeadersFile) errors.push(`${HEADERS_FILE} is missing from out/ (decision P10)`)
  const notices = path.join(outDir, NOTICES_FILE)
  if (!fs.existsSync(notices) || fs.statSync(notices).size === 0) {
    errors.push(`${NOTICES_FILE} is missing from out/ or empty, so the libraries' licence texts do not ship`)
  }
  const sorted = dataFiles.sort()
  const expected = [...BASE_DATA_FILES]
  const manifestFile = path.join(outDir, 'data', 'manifest.json')
  let published = false
  if (fs.existsSync(manifestFile)) {
    try {
      published = JSON.parse(fs.readFileSync(manifestFile, 'utf-8')).municipal_published === true
    } catch {
      errors.push('data/manifest.json is not valid JSON')
    }
  }
  if (published) expected.push(MUNICIPAL_DATA_FILE)
  if (newWards) {
    expected.push(NEW_WARDS_DATA, NEW_WARDS_README, ...NEW_WARDS_CSV)
    if (!fs.existsSync(path.join(outDir, NEW_WARDS_PAGE))) {
      errors.push(`${NEW_WARDS_PAGE} is missing from out/, but NEW_WARDS is on`)
    }
  }
  expected.sort()
  if (JSON.stringify(sorted) !== JSON.stringify(expected)) {
    errors.push(
      `out/data should hold exactly ${expected.join(' and ')}, found: ` +
        (sorted.join(', ') || 'nothing'),
    )
  }
  return errors
}
