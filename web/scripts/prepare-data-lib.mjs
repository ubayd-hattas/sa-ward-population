// Copies the two public release files into web/public/data/ (decisions P4, P7, O2).
//
// The ward table lives in `private/` inside the release folder and is behind the preview
// login. This code never opens it: it refuses any path with a `private` part, copies only the
// two names in PUBLIC_FILES, and refuses a file that holds a ward list or geometry.

import fs from 'node:fs'
import path from 'node:path'

export const PUBLIC_FILES = ['results.json', 'manifest.json']
export const DEFAULT_RELEASE_DIR = '../data/release/pilot-0.2.0'
// The only top-level keys each public file may hold: the properties of its entry in the
// release's schema.json (src/wardpop/export/pilot.py build_schema). A Python test checks that
// these lists equal the schema, so a new table cannot slip through unreviewed (decision W11).
export const ALLOWED_KEYS = {
  'results.json': [
    'title',
    'estimate_year',
    'pilot',
    'pilot_notice',
    'disclaimer',
    'model_version',
    'notes',
    'baselines',
    'model',
    'model_beside_baselines',
    'random_vs_spatial',
    'coverage_by_district',
    'interval_level',
    'coverage_target',
    'municipal_summary',
  ],
  'manifest.json': ['title', 'model_version', 'written', 'files', 'private_files', 'inputs'],
}
// Compared after normaliseKey. `wards` is also a count in results.json (wards scored), so it is
// only refused as a list.
// Municipality keys are refused too: the pilot names no municipality (decision W11).
const FORBIDDEN_KEYS = new Set([
  'wardcode',
  'wardid',
  'geometry',
  'coordinates',
  'municode',
  'muniname',
  'municipalitycode',
  'municipalityname',
])

export class PrepareDataError extends Error {
  constructor(message) {
    super(message)
    this.name = 'PrepareDataError'
  }
}

/** True when any part of the path is a folder or file called "private" (any case). */
export function isPrivatePath(candidate) {
  return candidate
    .split(/[\\/]+/)
    .some((part) => part.toLowerCase() === 'private')
}

function assertNotPrivate(candidate, label) {
  if (isPrivatePath(candidate)) {
    throw new PrepareDataError(
      `${label} is under a private folder (${candidate}). The ward table is not for the public ` +
        'site (decisions P7 and O2). Point PILOT_RELEASE_DIR at the release folder itself.',
    )
  }
}

// Case and punctuation are ignored, so Ward_Code, wardCode and ward-code are all the same key.
function normaliseKey(key) {
  return key.toLowerCase().replace(/[^a-z0-9]/g, '')
}

const EIGHT_DIGITS = /\b\d{8}\b/
const WKT_GEOMETRY = /^\s*(multi)?polygon\b/i
// A Western Cape local municipality code, such as WC011.
const WC_MUNICIPALITY = /\bWC0\d\d\b/

/** Why a key or string value must not reach the public site, or null when it is fine. */
function whyForbidden(key, item) {
  if (FORBIDDEN_KEYS.has(normaliseKey(key))) return 'is a ward, municipality or geometry key'
  if (WC_MUNICIPALITY.test(key)) return 'looks like a municipality code'
  if (normaliseKey(key) === 'wards' && Array.isArray(item)) return 'is a list of wards'
  if (EIGHT_DIGITS.test(key)) return 'looks like a ward code'
  return null
}

function whyForbiddenValue(item) {
  if (typeof item !== 'string') return null
  if (EIGHT_DIGITS.test(item)) return 'holds something that looks like a ward code'
  if (WKT_GEOMETRY.test(item)) return 'holds a WKT polygon'
  if (WC_MUNICIPALITY.test(item)) return 'holds something that looks like a municipality code'
  return null
}

function findForbidden(value, trail = '$') {
  if (Array.isArray(value)) {
    for (const [i, item] of value.entries()) {
      const found = findForbidden(item, `${trail}[${i}]`)
      if (found) return found
    }
  } else if (value && typeof value === 'object') {
    for (const [key, item] of Object.entries(value)) {
      const reason = whyForbidden(key, item)
      if (reason) return `${trail}.${key} ${reason}`
      const found = findForbidden(item, `${trail}.${key}`)
      if (found) return found
    }
  } else {
    const reason = whyForbiddenValue(value)
    if (reason) return `${trail} ${reason}`
  }
  return null
}

/** Remove every `private_files` key, at any depth. Returns how many were removed. */
function stripPrivateFiles(value) {
  let removed = 0
  if (Array.isArray(value)) {
    for (const item of value) removed += stripPrivateFiles(item)
  } else if (value && typeof value === 'object') {
    for (const key of Object.keys(value)) {
      if (normaliseKey(key) === 'privatefiles') {
        delete value[key]
        removed += 1
      } else {
        removed += stripPrivateFiles(value[key])
      }
    }
  }
  return removed
}

/**
 * Copy results.json and manifest.json into `destDir`.
 * `sourceDir` is the release folder, or the synthetic fixture folder when `useFixture` is set.
 * Returns the folder the files came from.
 */
export function prepareData({ sourceDir, fixtureDir, destDir, useFixture }) {
  const chosen = useFixture ? fixtureDir : sourceDir
  const resolved = path.resolve(chosen)
  assertNotPrivate(chosen, 'The data folder')
  assertNotPrivate(resolved, 'The data folder')

  if (!fs.existsSync(resolved) || !fs.statSync(resolved).isDirectory()) {
    throw new PrepareDataError(
      `No data folder at ${resolved}. Set PILOT_RELEASE_DIR to a pilot release folder, ` +
        'or set PILOT_USE_FIXTURE=1 to build from the synthetic fixture.',
    )
  }
  // A symlink must not lead into private/ either.
  assertNotPrivate(fs.realpathSync(resolved), 'The data folder')

  const contents = new Map()
  for (const name of PUBLIC_FILES) {
    const file = path.join(resolved, name)
    if (!fs.existsSync(file)) {
      throw new PrepareDataError(`Missing ${name} in ${resolved}.`)
    }
    assertNotPrivate(fs.realpathSync(file), name)
    const text = fs.readFileSync(file, 'utf-8')
    let parsed
    try {
      parsed = JSON.parse(text)
    } catch (error) {
      throw new PrepareDataError(`${name} is not valid JSON: ${error.message}`)
    }
    // The manifest names the private ward file and its hash. The public copy leaves that out,
    // wherever it sits. It goes before the scan, because the private file name is not a fault.
    const stripped = stripPrivateFiles(parsed)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new PrepareDataError(`${name}: the top level is not an object.`)
    }
    const unknown = Object.keys(parsed).filter((key) => !ALLOWED_KEYS[name].includes(key))
    if (unknown.length > 0) {
      throw new PrepareDataError(
        `${name}: unexpected top-level keys ${unknown.join(', ')}. Only the keys in the ` +
          'release schema reach the public site (decision W11).',
      )
    }
    const bad = findForbidden(parsed)
    if (bad) {
      throw new PrepareDataError(
        `${name}: ${bad}. The public site takes no ward table and no geometry (decisions L2, O2).`,
      )
    }
    contents.set(name, stripped > 0 ? JSON.stringify(parsed, null, 2) + '\n' : text)
  }

  // Start from an empty folder so an old file never lingers in the build.
  fs.rmSync(destDir, { recursive: true, force: true })
  fs.mkdirSync(destDir, { recursive: true })
  for (const [name, text] of contents) {
    fs.writeFileSync(path.join(destDir, name), text, 'utf-8')
  }
  return resolved
}
