// Checks a built out/ folder for anything private (decisions L2, O2, P7). Used by the postbuild
// step and by the tests, so both run the same rules.

import fs from 'node:fs'
import path from 'node:path'

const TEXT_FILE = /\.(html|json|txt|js|css|map)$/
// A JSON key, plain or escaped inside a script string (\"geometry\":).
const FORBIDDEN_KEY = /\\?"(geometry|coordinates|ward_code|ward_id)\\?"\s*:/i
// Geometry and table formats never belong in out/, wherever they sit. Charts are inline SVG
// inside the HTML, so a standalone .svg file is refused too.
const FORBIDDEN_FILE = /\.(geojson|pmtiles|fgb|csv|parquet|shp|gpkg|svg)$/i
const EXPECTED_DATA_FILES = ['data/manifest.json', 'data/results.json']
// The one non-HTML config file out/ may hold: Vercel reads response headers from it.
const HEADERS_FILE = 'vercel.json'
// Only headers are allowed in it, so it cannot add a rewrite, redirect or route to data.
const HEADERS_FILE_KEYS = ['headers']

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name)
    return entry.isDirectory() ? walk(full) : [full]
  })
}

function checkHeadersFile(file) {
  let parsed
  try {
    parsed = JSON.parse(fs.readFileSync(file, 'utf-8'))
  } catch {
    return [`${HEADERS_FILE}: is not valid JSON`]
  }
  const keys = parsed && typeof parsed === 'object' ? Object.keys(parsed) : []
  const extra = keys.filter((key) => !HEADERS_FILE_KEYS.includes(key))
  return extra.length > 0 ? [`${HEADERS_FILE}: has keys other than headers: ${extra.join(', ')}`] : []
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
    if (relative.split('/').some((part) => part.toLowerCase() === 'private')) {
      errors.push(`${relative}: path has a private part`)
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
    }
  }
  const sorted = dataFiles.sort()
  if (JSON.stringify(sorted) !== JSON.stringify(EXPECTED_DATA_FILES)) {
    errors.push(
      `out/data should hold exactly ${EXPECTED_DATA_FILES.join(' and ')}, found: ` +
        (sorted.join(', ') || 'nothing'),
    )
  }
  return errors
}
