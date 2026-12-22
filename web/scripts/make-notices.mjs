// `npm run notices`. Rewrites public/third-party-notices.txt after a dependency changes.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { NOTICES_FILE, noticesText } from './notices-lib.mjs'

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
fs.writeFileSync(path.join(webDir, 'public', NOTICES_FILE), noticesText(webDir))
console.log(`notices: wrote public/${NOTICES_FILE}`)
