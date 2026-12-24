// Runs after every `next build`, before check-out.mjs.
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { flattenSegments } from './flatten-segments-lib.mjs'

const outDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'out')
console.log(`flatten-segments: ${flattenSegments(outDir).length} preload files renamed`)
