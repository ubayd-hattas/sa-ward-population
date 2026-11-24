// Runs first in `npm run build` (the npm "prebuild" script). Deletes web/out/ so the check after
// the build can only see files this build wrote. Stops when the private-map flag is set,
// because a flagged build does not write to out/ (decision P11).
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { flagFault } from './check-out-lib.mjs'

const fault = flagFault(process.env)
if (fault) {
  console.error(`clean-out: ${fault}`)
  process.exit(1)
}
const outDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'out')
fs.rmSync(outDir, { recursive: true, force: true })
