// `npm run build:private`. Builds the site plus the private log error view into web/out-private/ (never web/out/).
// It sets NEXT_PUBLIC_PRIVATE_MAP=1 for the child processes only, then runs, in order:
// prepare-data (the site's own data and outlines), prepare-private-map (the log errors, checked
// against the ward index), next build, and the copy into out-private/.
import { spawnSync } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { FLAG_NAME, PrivateMapError, STAGING_DIR, publishToPrivateOut } from './private-map-lib.mjs'

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const env = { ...process.env, [FLAG_NAME]: '1' }
const nextBin = path.join(webDir, 'node_modules', 'next', 'dist', 'bin', 'next')

function run(args) {
  const result = spawnSync(process.execPath, args, { cwd: webDir, env, stdio: 'inherit' })
  if (result.status !== 0) process.exit(result.status ?? 1)
}

run([path.join('scripts', 'prepare-data.mjs')])
run([path.join('scripts', 'prepare-private-map.mjs')])
run([nextBin, 'build'])
try {
  const dest = publishToPrivateOut({ stagingDir: path.join(webDir, STAGING_DIR), webDir, env })
  console.log(`build-private-map: private map is in ${path.dirname(dest)}. Never deploy it.`)
} catch (error) {
  if (error instanceof PrivateMapError) {
    console.error(`build-private-map: ${error.message}`)
    process.exit(1)
  }
  throw error
}
