// Runs before `next build`. Environment:
//   NATIONAL_RELEASE_DIR  release folder to read (default ../data/release/v0.9.0)
//   PILOT_USE_FIXTURE     set to 1 to use the synthetic fixture in web/fixtures/national-synthetic
//                         (CI sets this name, so it stays the switch)
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { DEFAULT_RELEASE_DIR, PrepareDataError, prepareSiteData } from './prepare-site-data-lib.mjs'

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

try {
  const used = prepareSiteData({
    sourceDir: path.resolve(webDir, process.env.NATIONAL_RELEASE_DIR || DEFAULT_RELEASE_DIR),
    fixtureDir: path.join(webDir, 'fixtures', 'national-synthetic'),
    destDir: path.join(webDir, 'public', 'data'),
    useFixture: process.env.PILOT_USE_FIXTURE === '1',
  })
  console.log(`prepare-data: wrote manifest.json, wards.json and municipalities.json from ${used}`)
} catch (error) {
  if (error instanceof PrepareDataError) {
    console.error(`prepare-data: ${error.message}`)
    process.exit(1)
  }
  throw error
}
