// Copies the private ward outlines (one file per province) and the residuals into
// web/public-private/ (git-ignored). Refuses to run unless NEXT_PUBLIC_PRIVATE_MAP=1, and
// refuses web/public/ and web/out/ as destinations. Run it after prepare-data: it checks the
// outlines against web/public/data/wards.json.
// Environment:
//   PRIVATE_MAP_DIR     folder written by `python -m wardpop.ingest.outlines`
//                       (default ../data/private-map)
//   PILOT_USE_FIXTURE   set to 1 to use the synthetic fixture in web/fixtures/private-synthetic
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import {
  DEFAULT_SOURCE_DIR,
  PrivateMapError,
  STAGING_DIR,
  prepareDataset,
} from './private-map-lib.mjs'

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const useFixture = process.env.PILOT_USE_FIXTURE === '1'

try {
  const used = prepareDataset({
    sourceDir: useFixture
      ? path.join(webDir, 'fixtures', 'private-synthetic')
      : path.resolve(webDir, process.env.PRIVATE_MAP_DIR || DEFAULT_SOURCE_DIR),
    destDir: path.join(webDir, STAGING_DIR),
    webDir,
    env: process.env,
    wardsFile: path.join(webDir, 'public', 'data', 'wards.json'),
  })
  console.log(`prepare-private-map: copied the outlines and residuals from ${used}`)
} catch (error) {
  if (error instanceof PrivateMapError) {
    console.error(`prepare-private-map: ${error.message}`)
    process.exit(1)
  }
  throw error
}
