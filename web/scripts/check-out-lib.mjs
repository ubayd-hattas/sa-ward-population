// Checks a built out/ folder for anything private (decisions L2, W12, W14, P22, P23). Used by the
// postbuild step and by the tests, so both run the same rules.
//
// The national site names the release files on its downloads page and links to them on GitHub.
// It hosts none of them: no csv, parquet, schema or per-ward file may sit in out/.

import fs from 'node:fs'
import path from 'node:path'

const TEXT_FILE = /\.(html|json|txt|js|mjs|css|map)$/
// A JSON key, plain or escaped inside a script string (\"geometry\":).
const FORBIDDEN_KEY =
  /\\?"(geometry|coordinates|ward_code|ward_id|muni_code|muni_name|municipality_code|municipality_name)\\?"\s*:/i
// The private ward map (decision P11) must leave no trace in out/: no route, no worker folder,
// no data folder, no library, no flag name, no banner text, and no unquoted `coordinates: [`
// (the prose on /method says "its coordinates", which has no colon and bracket after it).
const PRIVATE_MAP_FOLDERS = ['map', 'map-worker', 'private-map', 'outlines']
const PRIVATE_MAP_TEXT = [
  [/maplibre/i, 'mentions maplibre'],
  [/NEXT_PUBLIC_PRIVATE_MAP/, 'mentions the private-map flag'],
  [/MDB ward geometry/, 'holds the private banner text'],
  [/coordinates\s*:\s*\[/, 'has an unquoted coordinates list'],
  [/\/private-map\//, 'mentions the private-map data folder'],
  [/outlines\/index/, 'mentions the outline index'],
]
// The private constrained estimate (decision W14) appears nowhere: not in a file name, not in text.
const CONSTRAINED = /constrained/i
// The private map's own table. `ward_estimates_2022` (the public file name) is allowed in prose.
const PRIVATE_WARD_TABLE = /ward_estimates(?!_2022)/i
// Release files the site only links to (a schema.json or manifest.json outside out/data is refused by the JSON rule below). They never sit in out/ (decision P23).
const RELEASE_FILE_NAME = /(^|\/)(ward_estimates_2022|municipality_estimates_2022)\.|(^|\/)api-static(\/|$)|LICENSE-DATA/i
// Geometry and table formats never belong in out/, wherever they sit. Charts are inline SVG
// inside the HTML, so a standalone .svg file is refused too.
const FORBIDDEN_FILE = /\.(geojson|pmtiles|fgb|csv|parquet|shp|gpkg|svg)$/i
// The site's own data: a manifest copy and a ward index, plus the municipal index when the
// manifest says municipal files are published (decision W17).
const BASE_DATA_FILES = ['data/manifest.json', 'data/wards.json']
const MUNICIPAL_DATA_FILE = 'data/municipalities.json'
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

/** One line per fault found under `outDir`. An empty list means the folder is clean. */
export function checkOut(outDir) {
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
    if (relative.split('/').some((part) => ['private', 'release-private'].includes(part.toLowerCase()))) {
      errors.push(`${relative}: path has a private part`)
    }
    for (const part of relative.split('/')) {
      if (PRIVATE_MAP_FOLDERS.includes(part.toLowerCase())) {
        errors.push(`${relative}: path has a private-map part (${part})`)
        break
      }
    }
    if (FORBIDDEN_FILE.test(relative)) errors.push(`${relative}: file type is not allowed in out/`)
    if (relative.startsWith('data/')) dataFiles.push(relative)
    if (/vercel\.json$/i.test(relative)) {
      if (relative !== HEADERS_FILE) errors.push(`${relative}: only out/${HEADERS_FILE} is allowed`)
      else errors.push(...checkHeadersFile(file))
    } else if (/\.json$/i.test(relative) && !relative.startsWith('data/')) {
      errors.push(`${relative}: no JSON file is allowed outside out/data except ${HEADERS_FILE}`)
    }
    if (TEXT_FILE.test(relative)) {
      const text = fs.readFileSync(file, 'utf-8')
      const key = text.match(FORBIDDEN_KEY)
      if (key) errors.push(`${relative}: has a ${key[1]} key`)
      if (PRIVATE_WARD_TABLE.test(text)) errors.push(`${relative}: mentions ward_estimates`)
      if (CONSTRAINED.test(text)) errors.push(`${relative}: mentions constrained`)
      if (/release-private/i.test(text)) errors.push(`${relative}: mentions release-private`)
      if (/ward_residuals/i.test(text)) errors.push(`${relative}: mentions ward_residuals`)
      for (const [pattern, why] of PRIVATE_MAP_TEXT) {
        if (pattern.test(text)) errors.push(`${relative}: ${why}`)
      }
    }
  }
  const hasHeadersFile = files.some(
    (file) => path.relative(outDir, file).replaceAll('\\', '/') === HEADERS_FILE,
  )
  if (!hasHeadersFile) errors.push(`${HEADERS_FILE} is missing from out/ (decision P10)`)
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
  expected.sort()
  if (JSON.stringify(sorted) !== JSON.stringify(expected)) {
    errors.push(
      `out/data should hold exactly ${expected.join(' and ')}, found: ` +
        (sorted.join(', ') || 'nothing'),
    )
  }
  return errors
}
