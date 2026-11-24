// Copies the private ward outlines and ward estimates into web/public-private/ (git-ignored).
// Refuses to run unless NEXT_PUBLIC_PRIVATE_MAP=1, and refuses web/public/ and web/out/.
// Environment:
//   PILOT_RELEASE_DIR   release folder to read (default ../data/release/pilot-0.2.0)
//   PILOT_USE_FIXTURE   set to 1 to use the synthetic fixture in web/fixtures/private-synthetic
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import {
  DEFAULT_RELEASE_DIR,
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
      : path.resolve(webDir, process.env.PILOT_RELEASE_DIR || DEFAULT_RELEASE_DIR),
    destDir: path.join(webDir, STAGING_DIR),
    webDir,
    env: process.env,
  })
  console.log(`prepare-private-map: copied the outlines and ward estimates from ${used}`)
} catch (error) {
  if (error instanceof PrivateMapError) {
    console.error(`prepare-private-map: ${error.message}`)
    process.exit(1)
  }
  throw error
}
