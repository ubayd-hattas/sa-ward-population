// Runs before `next build`. Environment:
//   PILOT_RELEASE_DIR   release folder to read (default ../data/release/pilot-0.1.0)
//   PILOT_USE_FIXTURE   set to 1 to use the synthetic fixture in web/fixtures/pilot-synthetic
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { DEFAULT_RELEASE_DIR, PrepareDataError, prepareData } from './prepare-data-lib.mjs'

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

try {
  const used = prepareData({
    sourceDir: path.resolve(webDir, process.env.PILOT_RELEASE_DIR || DEFAULT_RELEASE_DIR),
    fixtureDir: path.join(webDir, 'fixtures', 'pilot-synthetic'),
    destDir: path.join(webDir, 'public', 'data'),
    useFixture: process.env.PILOT_USE_FIXTURE === '1',
  })
  console.log(`prepare-data: copied results.json and manifest.json from ${used}`)
} catch (error) {
  if (error instanceof PrepareDataError) {
    console.error(`prepare-data: ${error.message}`)
    process.exit(1)
  }
  throw error
}
