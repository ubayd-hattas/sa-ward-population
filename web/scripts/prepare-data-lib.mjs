// Copies the two public release files into web/public/data/ (decisions P4, P7, O2).
//
// The ward table lives in `private/` inside the release folder and is behind the preview
// login. This code never opens it: it refuses any path with a `private` part, copies only the
// two names in PUBLIC_FILES, and refuses a file that holds a ward list or geometry.

import fs from 'node:fs'
import path from 'node:path'

export const PUBLIC_FILES = ['results.json', 'manifest.json']
export const DEFAULT_RELEASE_DIR = '../data/release/pilot-0.1.0'
// `wards` is also a count in results.json (wards scored), so it is only refused as a list.
const FORBIDDEN_KEYS = new Set(['ward_code', 'geometry', 'coordinates'])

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

function findForbiddenKey(value, trail = '$') {
  if (Array.isArray(value)) {
    for (const [i, item] of value.entries()) {
      const found = findForbiddenKey(item, `${trail}[${i}]`)
      if (found) return found
    }
  } else if (value && typeof value === 'object') {
    for (const [key, item] of Object.entries(value)) {
      if (FORBIDDEN_KEYS.has(key) || (key === 'wards' && Array.isArray(item))) {
        return `${trail}.${key}`
      }
      const found = findForbiddenKey(item, `${trail}.${key}`)
      if (found) return found
    }
  }
  return null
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
    const bad = findForbiddenKey(parsed)
    if (bad) {
      throw new PrepareDataError(
        `${name} has a ${bad.split('.').pop()} key at ${bad}. The public site takes no ward ` +
          'table and no geometry (decisions L2, O2).',
      )
    }
    if (name === 'manifest.json' && parsed && typeof parsed === 'object') {
      // The manifest names the private ward file and its hash. The public copy leaves that out.
      delete parsed.private_files
      contents.set(name, JSON.stringify(parsed, null, 2) + '\n')
    } else {
      contents.set(name, text)
    }
  }

  // Start from an empty folder so an old file never lingers in the build.
  fs.rmSync(destDir, { recursive: true, force: true })
  fs.mkdirSync(destDir, { recursive: true })
  for (const [name, text] of contents) {
    fs.writeFileSync(path.join(destDir, name), text, 'utf-8')
  }
  return resolved
}
