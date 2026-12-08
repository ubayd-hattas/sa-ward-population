// Helpers for the private ward map (task T5.4m, decisions L2, L4, P11).
//
// The map holds MDB ward geometry, so it never goes near the public build. The rules are:
//   - nothing here runs unless NEXT_PUBLIC_PRIVATE_MAP is "1";
//   - the two input files are copied into web/public-private/ and nowhere else;
//   - the finished build lives in web/out-private/, never web/out/;
//   - web/public/ and web/out/ are refused as destinations by name and by path.

import fs from 'node:fs'
import path from 'node:path'

export const FLAG_NAME = 'NEXT_PUBLIC_PRIVATE_MAP'
export const GEOJSON_FILE = 'wards_wc_simplified.geojson'
export const ESTIMATES_FILE = 'ward_estimates.json'
export const DATA_FILES = [GEOJSON_FILE, ESTIMATES_FILE]
// Per-ward log errors from `wardpop evaluate`. Optional: the map works without it.
export const RESIDUALS_FILE = 'ward_residuals.json'
export const DEFAULT_RELEASE_DIR = '../data/release/pilot-0.2.0'
export const STAGING_DIR = 'public-private'
export const PRIVATE_OUT_DIR = 'out-private'
// The folder inside out-private/ the browser fetches the two files from.
export const BROWSER_FOLDER = 'private-map'
export const WORKER_FOLDER = 'map-worker'
export const WORKER_FILE = 'maplibre-gl-worker.mjs'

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
      `Missing ${label} at ${file}. Run: uv run wardpop export --pilot --with-private-map`,
    )
  }
  try {
    return JSON.parse(text)
  } catch (error) {
    throw new PrivateMapError(`${label} is not valid JSON: ${error.message}`)
  }
}

/** The faults in the two parsed files, one line each. An empty list means they fit. */
export function checkData(collection, estimates) {
  const faults = []
  if (!collection || collection.type !== 'FeatureCollection' || !Array.isArray(collection.features)) {
    return ['the geometry file is not a GeoJSON FeatureCollection']
  }
  if (!estimates || !Array.isArray(estimates.wards)) {
    return ['the ward estimates file has no wards list']
  }
  if (collection.features.length === 0 || estimates.wards.length === 0) {
    return ['the geometry or the ward list is empty']
  }
  for (const feature of collection.features) {
    const props = feature?.properties
    if (typeof props?.ward_id !== 'string' || props.boundary_year !== 2020) {
      faults.push('a feature lacks a string ward_id or boundary_year 2020')
      break
    }
  }
  for (const ward of estimates.wards) {
    if (typeof ward?.ward_code !== 'string' || ward.boundary_year !== 2020) {
      faults.push('a ward record lacks a string ward_code or boundary_year 2020')
      break
    }
  }
  if (faults.length > 0) return faults
  const codes = new Set(estimates.wards.map((ward) => ward.ward_code))
  const matched = collection.features.filter((f) => codes.has(f.properties.ward_id)).length
  if (matched !== collection.features.length || matched !== codes.size) {
    faults.push(
      `ward ids do not match: ${collection.features.length} outlines, ${codes.size} ward records, ` +
        `${matched} in common`,
    )
  }
  return faults
}

/** Faults in the parsed residuals file against the ward records. An empty list means it fits. */
export function checkResiduals(residuals, estimates) {
  if (!residuals || !Array.isArray(residuals.wards) || residuals.wards.length === 0) {
    return ['the residuals file has no wards list']
  }
  const codes = new Set(estimates.wards.map((ward) => ward.ward_code))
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
  const matched = residuals.wards.filter((ward) => codes.has(ward.ward_code)).length
  if (matched !== residuals.wards.length || matched !== codes.size) {
    return [
      `residuals do not match the ward records: ${residuals.wards.length} residuals, ` +
        `${codes.size} ward records, ${matched} in common`,
    ]
  }
  return []
}

/**
 * Copy the private files from `sourceDir` into `destDir` (web/public-private/).
 * Returns the folder they came from.
 */
export function prepareDataset({ sourceDir, destDir, webDir, env }) {
  assertFlag(env)
  assertDestination(destDir, webDir, STAGING_DIR)
  const resolved = path.resolve(sourceDir)
  if (!fs.existsSync(resolved) || !fs.statSync(resolved).isDirectory()) {
    throw new PrivateMapError(
      `No data folder at ${resolved}. Set PILOT_RELEASE_DIR to the pilot release folder, ` +
        'or PILOT_USE_FIXTURE=1 for the synthetic fixture.',
    )
  }
  // The release keeps both files in private/; the fixture keeps them in the folder itself.
  const priorFolder = path.join(resolved, 'private')
  const folder = fs.existsSync(priorFolder) ? priorFolder : resolved
  const collection = readJson(path.join(folder, GEOJSON_FILE), GEOJSON_FILE)
  const estimates = readJson(path.join(folder, ESTIMATES_FILE), ESTIMATES_FILE)
  const faults = checkData(collection, estimates)
  if (faults.length > 0) throw new PrivateMapError(faults.join('; '))
  const hasResiduals = fs.existsSync(path.join(folder, RESIDUALS_FILE))
  if (hasResiduals) {
    const residuals = readJson(path.join(folder, RESIDUALS_FILE), RESIDUALS_FILE)
    const residualFaults = checkResiduals(residuals, estimates)
    if (residualFaults.length > 0) throw new PrivateMapError(residualFaults.join('; '))
  }

  fs.rmSync(destDir, { recursive: true, force: true })
  fs.mkdirSync(destDir, { recursive: true })
  for (const name of DATA_FILES) fs.copyFileSync(path.join(folder, name), path.join(destDir, name))
  if (hasResiduals) {
    fs.copyFileSync(path.join(folder, RESIDUALS_FILE), path.join(destDir, RESIDUALS_FILE))
  }
  return folder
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
  // MapLibre runs its drawing code in a web worker. The bundler cannot place that file, so it
  // is copied beside the build and the page points MapLibre at it (same origin, no CDN).
  const workerSource = path.join(webDir, 'node_modules', 'maplibre-gl', 'dist', WORKER_FILE)
  if (!fs.existsSync(workerSource)) {
    throw new PrivateMapError(`${workerSource} is missing. Run npm ci.`)
  }
  const workerDest = path.join(outDir, WORKER_FOLDER)
  assertDestination(workerDest, webDir, PRIVATE_OUT_DIR)
  fs.rmSync(workerDest, { recursive: true, force: true })
  fs.mkdirSync(workerDest, { recursive: true })
  fs.copyFileSync(workerSource, path.join(workerDest, WORKER_FILE))
  for (const name of DATA_FILES) {
    if (!fs.existsSync(path.join(stagingDir, name))) {
      throw new PrivateMapError(`${name} is not in ${stagingDir}. Run prepare-private-map first.`)
    }
  }
  fs.rmSync(dest, { recursive: true, force: true })
  fs.mkdirSync(dest, { recursive: true })
  for (const name of DATA_FILES) fs.copyFileSync(path.join(stagingDir, name), path.join(dest, name))
  if (fs.existsSync(path.join(stagingDir, RESIDUALS_FILE))) {
    fs.copyFileSync(path.join(stagingDir, RESIDUALS_FILE), path.join(dest, RESIDUALS_FILE))
  }
  return dest
}
