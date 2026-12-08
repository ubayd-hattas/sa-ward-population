// Checks a built out/ folder for anything private (decisions L2, O2, P7). Used by the postbuild
// step and by the tests, so both run the same rules.

import fs from 'node:fs'
import path from 'node:path'

const TEXT_FILE = /\.(html|json|txt|js|mjs|css|map)$/
// A JSON key, plain or escaped inside a script string (\"geometry\":).
const FORBIDDEN_KEY =
  /\\?"(geometry|coordinates|ward_code|ward_id|muni_code|muni_name|municipality_code|municipality_name)\\?"\s*:/i
// The private ward map (decision P11) must leave no trace in out/: no route, no worker folder,
// no data folder, no library, no flag name, no banner text, and no unquoted `coordinates: [`
// (the prose on /method says "its coordinates", which has no colon and bracket after it).
const PRIVATE_MAP_FOLDERS = ['map', 'map-worker', 'private-map']
const PRIVATE_MAP_TEXT = [
  [/maplibre/i, 'mentions maplibre'],
  [/NEXT_PUBLIC_PRIVATE_MAP/, 'mentions the private-map flag'],
  [/MDB ward geometry/, 'holds the private banner text'],
  [/coordinates\s*:\s*\[/, 'has an unquoted coordinates list'],
]
// A Western Cape local municipality code, such as WC011 (decision W11).
const WC_MUNICIPALITY = /\bWC0\d\d\b/
// Geometry and table formats never belong in out/, wherever they sit. Charts are inline SVG
// inside the HTML, so a standalone .svg file is refused too.
const FORBIDDEN_FILE = /\.(geojson|pmtiles|fgb|csv|parquet|shp|gpkg|svg)$/i
const EXPECTED_DATA_FILES = ['data/manifest.json', 'data/results.json']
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
    if (/ward_estimates/i.test(relative)) errors.push(`${relative}: file name says ward_estimates`)
    if (/ward_residuals/i.test(relative)) errors.push(`${relative}: file name says ward_residuals`)
    if (relative.split('/').some((part) => part.toLowerCase() === 'private')) {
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
      if (/ward_estimates/i.test(text)) errors.push(`${relative}: mentions ward_estimates`)
      if (/ward_residuals/i.test(text)) errors.push(`${relative}: mentions ward_residuals`)
      for (const [pattern, why] of PRIVATE_MAP_TEXT) {
        if (pattern.test(text)) errors.push(`${relative}: ${why}`)
      }
      const code = text.match(WC_MUNICIPALITY)
      if (code) errors.push(`${relative}: holds a municipality code (${code[0]})`)
    }
  }
  const hasHeadersFile = files.some(
    (file) => path.relative(outDir, file).replaceAll('\\', '/') === HEADERS_FILE,
  )
  if (!hasHeadersFile) errors.push(`${HEADERS_FILE} is missing from out/ (decision P10)`)
  const sorted = dataFiles.sort()
  if (JSON.stringify(sorted) !== JSON.stringify(EXPECTED_DATA_FILES)) {
    errors.push(
      `out/data should hold exactly ${EXPECTED_DATA_FILES.join(' and ')}, found: ` +
        (sorted.join(', ') || 'nothing'),
    )
  }
  return errors
}
