// Runs before `next build`. Environment:
//   NATIONAL_RELEASE_DIR  release folder to read (default ../data/release/v1.0.0)
//   PUBLIC_MAP_DIR        folder with the simplified ward outlines (default ../data/public-map)
//   PILOT_USE_FIXTURE     set to 1 to use the synthetic fixtures in web/fixtures/national-synthetic
//                         and web/fixtures/map-synthetic (CI sets this name, so it stays the switch)
//   NEW_WARDS             set to 1 to add the 2026-ward files from ../data/release/new-wards-v0.1.0
//                         (the fixture is web/fixtures/new-wards-synthetic). Unset: they are deleted
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { DEFAULT_MAP_DIR, MapFilesError, WORKER_FILE, prepareMap } from './map-data-lib.mjs'
import { DEFAULT_NEW_WARDS_DIR, NEW_WARDS_FOLDER, prepareNewWards } from './new-wards-lib.mjs'
import { DEFAULT_RELEASE_DIR, PrepareDataError, prepareSiteData } from './prepare-site-data-lib.mjs'

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

try {
  const used = prepareSiteData({
    sourceDir: path.resolve(webDir, process.env.NATIONAL_RELEASE_DIR || DEFAULT_RELEASE_DIR),
    fixtureDir: path.join(webDir, 'fixtures', 'national-synthetic'),
    destDir: path.join(webDir, 'public', 'data'),
    useFixture: process.env.PILOT_USE_FIXTURE === '1',
  })
  const written = fs.readdirSync(path.join(webDir, 'public', 'data')).sort().join(', ')
  console.log(`prepare-data: wrote ${written} from ${used}`)
  const map = prepareMap({
    sourceDir:
      process.env.PILOT_USE_FIXTURE === '1'
        ? path.join(webDir, 'fixtures', 'map-synthetic')
        : path.resolve(webDir, process.env.PUBLIC_MAP_DIR || DEFAULT_MAP_DIR),
    publicDir: path.join(webDir, 'public'),
    wardsFile: path.join(webDir, 'public', 'data', 'wards.json'),
    workerSource: path.join(webDir, 'node_modules', 'maplibre-gl', 'dist', WORKER_FILE),
  })
  console.log(`prepare-data: copied nine outline files, their index and the map worker from ${map}`)
  const newWards = prepareNewWards({
    enabled: process.env.NEW_WARDS === '1',
    useFixture: process.env.PILOT_USE_FIXTURE === '1',
    sourceDir: path.resolve(webDir, DEFAULT_NEW_WARDS_DIR),
    fixtureDir: path.join(webDir, 'fixtures', 'new-wards-synthetic'),
    destDir: path.join(webDir, 'public', 'data', NEW_WARDS_FOLDER),
  })
  if (newWards) console.log(`prepare-data: wrote data/${NEW_WARDS_FOLDER}/ from ${newWards}`)
} catch (error) {
  if (error instanceof PrepareDataError || error instanceof MapFilesError) {
    console.error(`prepare-data: ${error.message}`)
    process.exit(1)
  }
  throw error
}
