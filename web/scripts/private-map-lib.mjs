// Helpers for the private log error view (decisions M25, P18, P25).
//
// The view is the public map plus the per-ward log errors, which are never published. The rules:
//   - nothing here runs unless NEXT_PUBLIC_PRIVATE_MAP is "1";
//   - ward_residuals.json is copied into web/public-private/ and nowhere else;
//   - the finished build lives in web/out-private/, never web/out/;
//   - web/public/ and web/out/ are refused as destinations by name and by path.
//
// The file is written by `uv run python -m wardpop.ingest.outlines`, to data/private-map/.

import fs from 'node:fs'
import path from 'node:path'

export const FLAG_NAME = 'NEXT_PUBLIC_PRIVATE_MAP'
export const RESIDUALS_FILE = 'ward_residuals.json'
export const DEFAULT_SOURCE_DIR = '../data/private-map'
export const STAGING_DIR = 'public-private'
export const PRIVATE_OUT_DIR = 'out-private'
// The folder inside out-private/ the browser fetches the file from.
export const BROWSER_FOLDER = 'private-map'

export class PrivateMapError extends Error {
  constructor(message) {
    super(message)
    this.name = 'PrivateMapError'
  }
}

export function assertFlag(env) {
  if (env[FLAG_NAME] !== '1') {
    throw new PrivateMapError(
      `${FLAG_NAME} is not "1", so this does nothing. The private map is built only on purpose: ` +
        'see docs/private-map.md.',
    )
  }
}

/** True when `candidate` is `folder` itself or sits anywhere inside it. */
export function isInside(candidate, folder) {
  const relative = path.relative(path.resolve(folder), path.resolve(candidate))
  return relative === '' || (!relative.startsWith('..') && !path.isAbsolute(relative))
}

/**
 * Refuse a destination when any part of its path that already exists, from web/ downward, is a
 * symlink or junction (a link could point a "public-private" folder at web/public), and when the
 * deepest existing parent resolves to a real path outside web/ or inside web/public or web/out.
 */
function assertNoLinks(dest, webDir) {
  const web = path.resolve(webDir)
  const target = path.resolve(dest)
  if (!isInside(target, web)) {
    throw new PrivateMapError(`Refusing to write to ${dest}: it is outside web/.`)
  }
  let current = web
  let deepest = web
  for (const part of path.relative(web, target).split(path.sep).filter(Boolean)) {
    current = path.join(current, part)
    let stat
    try {
      stat = fs.lstatSync(current)
    } catch {
      break
    }
    if (stat.isSymbolicLink()) {
      throw new PrivateMapError(`Refusing to write to ${dest}: ${current} is a symlink or junction.`)
    }
    deepest = current
  }
  const real = fs.realpathSync(deepest)
  const realWeb = fs.realpathSync(web)
  if (!isInside(real, realWeb)) {
    throw new PrivateMapError(`Refusing to write to ${dest}: it resolves outside web/.`)
  }
  for (const forbidden of ['public', 'out']) {
    const folder = path.join(web, forbidden)
    if (fs.existsSync(folder) && isInside(real, fs.realpathSync(folder))) {
      throw new PrivateMapError(
        `Refusing to write to ${dest}: it resolves into web/${forbidden}/, the public build.`,
      )
    }
  }
}

/** Refuse a destination that is, or sits in, web/public, web/out or anything but `allowed`. */
export function assertDestination(dest, webDir, allowed) {
  assertNoLinks(dest, webDir)
  for (const forbidden of ['public', 'out']) {
    if (isInside(dest, path.join(webDir, forbidden))) {
      throw new PrivateMapError(
        `Refusing to write to ${dest}: web/${forbidden}/ is part of the public build.`,
      )
    }
  }
  if (!isInside(dest, path.join(webDir, allowed))) {
    throw new PrivateMapError(`Refusing to write to ${dest}: only web/${allowed}/ is allowed.`)
  }
}

function readJson(file, label) {
  let text
  try {
    text = fs.readFileSync(file, 'utf-8')
  } catch {
    throw new PrivateMapError(
      `Missing ${label} at ${file}. Run: uv run python -m wardpop.ingest.outlines`,
    )
  }
  try {
    return JSON.parse(text)
  } catch (error) {
    throw new PrivateMapError(`${label} is not valid JSON: ${error.message}`)
  }
}

/** The ward ids in the site's ward index (web/public/data/wards.json), or null when absent. */
export function readWardIds(wardsFile) {
  if (!wardsFile || !fs.existsSync(wardsFile)) return null
  const index = readJson(wardsFile, 'the site ward index')
  if (!Array.isArray(index?.rows)) throw new PrivateMapError('the site ward index has no rows')
  return new Set(index.rows.map((row) => row[0]))
}

/** Faults in the parsed residuals file against the ward ids. An empty list means it fits. */
export function checkResiduals(residuals, wardIds) {
  if (!residuals || !Array.isArray(residuals.wards) || residuals.wards.length === 0) {
    return ['the residuals file has no wards list']
  }
  for (const ward of residuals.wards) {
    if (
      typeof ward?.ward_code !== 'string' ||
      ward.boundary_year !== 2020 ||
      typeof ward.log_error !== 'number' ||
      !Number.isFinite(ward.log_error)
    ) {
      return ['a residual record lacks a string ward_code, boundary_year 2020 or a log_error']
    }
  }
  const codes = new Set(residuals.wards.map((ward) => ward.ward_code))
  if (codes.size !== residuals.wards.length) return ['a ward appears twice in the residuals file']
  if (wardIds) {
    const matched = [...codes].filter((code) => wardIds.has(code)).length
    if (matched !== codes.size || matched !== wardIds.size) {
      return [
        `residuals do not cover the wards: ${codes.size} residuals, ${wardIds.size} wards, ` +
          `${matched} in common`,
      ]
    }
  }
  return []
}

/**
 * Copy the residuals from `sourceDir` into `destDir` (web/public-private/). `wardsFile` is the
 * site's ward index, which they must match. Returns the folder they came from.
 */
export function prepareDataset({ sourceDir, destDir, webDir, env, wardsFile }) {
  assertFlag(env)
  assertDestination(destDir, webDir, STAGING_DIR)
  const resolved = path.resolve(sourceDir)
  const residuals = readJson(path.join(resolved, RESIDUALS_FILE), RESIDUALS_FILE)
  const faults = checkResiduals(residuals, readWardIds(wardsFile))
  if (faults.length > 0) throw new PrivateMapError(faults.join('; '))
  fs.rmSync(destDir, { recursive: true, force: true })
  fs.mkdirSync(destDir, { recursive: true })
  fs.copyFileSync(path.join(resolved, RESIDUALS_FILE), path.join(destDir, RESIDUALS_FILE))
  return resolved
}

/** Copy web/public-private/ into web/out-private/private-map/, after the build. */
export function publishToPrivateOut({ stagingDir, webDir, env }) {
  assertFlag(env)
  const outDir = path.join(webDir, PRIVATE_OUT_DIR)
  const dest = path.join(outDir, BROWSER_FOLDER)
  assertDestination(dest, webDir, PRIVATE_OUT_DIR)
  if (!fs.existsSync(outDir)) {
    throw new PrivateMapError(`${outDir} does not exist. The private build did not run.`)
  }
  if (!fs.existsSync(path.join(stagingDir, RESIDUALS_FILE))) {
    throw new PrivateMapError(`${RESIDUALS_FILE} is not in ${stagingDir}. Run prepare-private-map first.`)
  }
  fs.rmSync(dest, { recursive: true, force: true })
  fs.cpSync(stagingDir, dest, { recursive: true })
  return dest
}
