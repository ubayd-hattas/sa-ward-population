// Helpers for the private ward map (tasks T5.4m and G9, decisions L2, L4, W12, P11).
//
// The map holds MDB ward geometry, so it never goes near the public build. The rules are:
//   - nothing here runs unless NEXT_PUBLIC_PRIVATE_MAP is "1";
//   - the input files (one outline file per province, an index and the residuals) are copied into
//     web/public-private/ and nowhere else;
//   - the finished build lives in web/out-private/, never web/out/;
//   - web/public/ and web/out/ are refused as destinations by name and by path.
//
// The input folder is written by `uv run python -m wardpop.ingest.outlines`. The ward estimates
// themselves are not copied here: the map reads the site's own web/public/data/wards.json.

import fs from 'node:fs'
import path from 'node:path'

export const FLAG_NAME = 'NEXT_PUBLIC_PRIVATE_MAP'
export const PROVINCE_CODES = ['WC', 'EC', 'NC', 'FS', 'KZN', 'NW', 'GT', 'MP', 'LIM']
export const OUTLINES_FOLDER = 'outlines'
export const INDEX_FILE = 'index.json'
// Per-ward log errors for all wards. Optional: the map works without it.
export const RESIDUALS_FILE = 'ward_residuals.json'
export const DEFAULT_SOURCE_DIR = '../data/private-map'
export const STAGING_DIR = 'public-private'
export const PRIVATE_OUT_DIR = 'out-private'
// The folder inside out-private/ the browser fetches the files from.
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

/**
 * The faults in the parsed index and province collections, one line each. An empty list means
 * they fit. `collections` maps a province code to its parsed file. When `wardIds` is given, the
 * outlines must cover exactly those wards.
 */
export function checkData(index, collections, wardIds) {
  const faults = []
  if (!index || !Array.isArray(index.provinces) || index.boundary_year !== 2020) {
    return ['the outline index has no provinces list or is not on 2020 wards']
  }
  const listed = index.provinces.map((entry) => entry?.province)
  if (JSON.stringify(listed) !== JSON.stringify(PROVINCE_CODES)) {
    return [`the outline index lists ${listed.join(', ')}, not the nine provinces in order`]
  }
  const seen = new Map()
  for (const entry of index.provinces) {
    const code = entry.province
    const collection = collections[code]
    if (
      typeof entry.file !== 'string' ||
      !Number.isInteger(entry.wards) ||
      !(entry.bytes > 0) ||
      !Array.isArray(entry.bounds) ||
      entry.bounds.length !== 4 ||
      !entry.bounds.every((v) => Number.isFinite(v))
    ) {
      faults.push(`${code}: the index entry lacks a file, ward count, size or bounds`)
      continue
    }
    if (!collection || collection.type !== 'FeatureCollection' || !Array.isArray(collection.features)) {
      faults.push(`${code}: the outline file is not a GeoJSON FeatureCollection`)
      continue
    }
    if (collection.features.length === 0 || collection.features.length !== entry.wards) {
      faults.push(`${code}: ${collection.features.length} outlines, the index says ${entry.wards}`)
    }
    for (const feature of collection.features) {
      const props = feature?.properties
      if (typeof props?.ward_id !== 'string' || props.boundary_year !== 2020) {
        faults.push(`${code}: a feature lacks a string ward_id or boundary_year 2020`)
        break
      }
      if (seen.has(props.ward_id)) {
        faults.push(`${code}: ward ${props.ward_id} is also in ${seen.get(props.ward_id)}`)
        break
      }
      seen.set(props.ward_id, code)
    }
  }
  if (wardIds && faults.length === 0) {
    const missing = [...wardIds].filter((id) => !seen.has(id))
    const extra = [...seen.keys()].filter((id) => !wardIds.has(id))
    if (missing.length > 0 || extra.length > 0) {
      faults.push(
        `ward ids do not match the site's ward index: ${missing.length} wards have no outline` +
          (missing[0] ? ` (for example ${missing[0]})` : '') +
          `, ${extra.length} outlines are not wards` +
          (extra[0] ? ` (for example ${extra[0]})` : ''),
      )
    }
  }
  return faults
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
 * Copy the private files from `sourceDir` into `destDir` (web/public-private/): the province
 * outline files, their index and, when present, the residuals. `wardsFile` is the site's ward
 * index, which the outlines and residuals must match. Returns the folder they came from.
 */
export function prepareDataset({ sourceDir, destDir, webDir, env, wardsFile }) {
  assertFlag(env)
  assertDestination(destDir, webDir, STAGING_DIR)
  const resolved = path.resolve(sourceDir)
  if (!fs.existsSync(resolved) || !fs.statSync(resolved).isDirectory()) {
    throw new PrivateMapError(
      `No data folder at ${resolved}. Run uv run python -m wardpop.ingest.outlines, or set ` +
        'PRIVATE_MAP_DIR to its output, or PILOT_USE_FIXTURE=1 for the synthetic fixture.',
    )
  }
  const outlinesDir = path.join(resolved, OUTLINES_FOLDER)
  const index = readJson(path.join(outlinesDir, INDEX_FILE), INDEX_FILE)
  const collections = {}
  for (const entry of Array.isArray(index?.provinces) ? index.provinces : []) {
    if (typeof entry?.file !== 'string' || /[\\/]/.test(entry.file)) {
      throw new PrivateMapError('the outline index names a file that is not a plain file name')
    }
    collections[entry.province] = readJson(path.join(outlinesDir, entry.file), entry.file)
  }
  const wardIds = readWardIds(wardsFile)
  const faults = checkData(index, collections, wardIds)
  if (faults.length > 0) throw new PrivateMapError(faults.join('; '))
  const hasResiduals = fs.existsSync(path.join(resolved, RESIDUALS_FILE))
  if (hasResiduals) {
    const residuals = readJson(path.join(resolved, RESIDUALS_FILE), RESIDUALS_FILE)
    const residualFaults = checkResiduals(residuals, wardIds)
    if (residualFaults.length > 0) throw new PrivateMapError(residualFaults.join('; '))
  }

  fs.rmSync(destDir, { recursive: true, force: true })
  fs.mkdirSync(path.join(destDir, OUTLINES_FOLDER), { recursive: true })
  fs.copyFileSync(
    path.join(outlinesDir, INDEX_FILE),
    path.join(destDir, OUTLINES_FOLDER, INDEX_FILE),
  )
  for (const entry of index.provinces) {
    fs.copyFileSync(
      path.join(outlinesDir, entry.file),
      path.join(destDir, OUTLINES_FOLDER, entry.file),
    )
  }
  if (hasResiduals) {
    fs.copyFileSync(path.join(resolved, RESIDUALS_FILE), path.join(destDir, RESIDUALS_FILE))
  }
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
  // MapLibre runs its drawing code in a web worker. The bundler cannot place that file, so it
  // is copied beside the build and the page points MapLibre at it (same origin, no CDN).
  const workerSource = path.join(webDir, 'node_modules', 'maplibre-gl', 'dist', WORKER_FILE)
  if (!fs.existsSync(workerSource)) {
    throw new PrivateMapError(`${workerSource} is missing. Run npm ci.`)
  }
  const workerDest = path.join(outDir, WORKER_FOLDER)
  assertDestination(workerDest, webDir, PRIVATE_OUT_DIR)
  if (!fs.existsSync(path.join(stagingDir, OUTLINES_FOLDER, INDEX_FILE))) {
    throw new PrivateMapError(
      `${OUTLINES_FOLDER}/${INDEX_FILE} is not in ${stagingDir}. Run prepare-private-map first.`,
    )
  }
  fs.rmSync(workerDest, { recursive: true, force: true })
  fs.mkdirSync(workerDest, { recursive: true })
  fs.copyFileSync(workerSource, path.join(workerDest, WORKER_FILE))
  fs.rmSync(dest, { recursive: true, force: true })
  fs.cpSync(stagingDir, dest, { recursive: true })
  return dest
}
