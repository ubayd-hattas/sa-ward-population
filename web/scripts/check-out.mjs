// Runs after every `next build` (the npm "postbuild" script). Fails the build when out/ holds
// anything private.
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { checkOut, flagFault } from './check-out-lib.mjs'

// A flagged build writes to out-private/, so web/out/ here could be stale: refuse to bless it.
const fault = flagFault(process.env)
if (fault) {
  console.error(`check-out: ${fault}`)
  process.exit(1)
}

const outDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'out')
const newWards = process.env.NEW_WARDS === '1'
const errors = checkOut(outDir, { newWards })
if (errors.length > 0) {
  console.error('check-out: the build folder is not clean:')
  for (const error of errors) console.error(`  ${error}`)
  process.exit(1)
}
if (newWards) console.log('check-out: NEW_WARDS=1, so out/ also holds the 2026-ward page and its three files')
console.log('check-out: out/ holds the nine simplified outline files the map draws, and no other geometry, private path, ward key or extra data file')
