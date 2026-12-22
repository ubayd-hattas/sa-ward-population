// `npm run serve:private`. Serves web/out-private/ on this computer only (127.0.0.1).
// Environment: PORT (default 4173). It never listens on a network address.
import fs from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { PRIVATE_OUT_DIR, isInside } from './private-map-lib.mjs'

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const root = path.join(webDir, PRIVATE_OUT_DIR)
const port = Number(process.env.PORT || 4173)
const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8', // a module worker is refused without a JavaScript type
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.geojson': 'application/geo+json; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
  '.ico': 'image/x-icon',
}

if (!fs.existsSync(root)) {
  console.error('serve-private-map: web/out-private/ does not exist. Run: npm run build:private')
  process.exit(1)
}

const server = http.createServer((request, response) => {
  const url = new URL(request.url ?? '/', 'http://localhost')
  let target = path.join(root, decodeURIComponent(url.pathname))
  if (!isInside(target, root)) {
    response.writeHead(403).end('Forbidden')
    return
  }
  if (fs.existsSync(target) && fs.statSync(target).isDirectory()) target = path.join(target, 'index.html')
  if (!fs.existsSync(target) || !fs.statSync(target).isFile()) {
    response.writeHead(404).end('Not found')
    return
  }
  response.writeHead(200, {
    'Content-Type': TYPES[path.extname(target)] ?? 'application/octet-stream',
    'X-Robots-Tag': 'noindex, nofollow',
    'Cache-Control': 'no-store',
  })
  fs.createReadStream(target).pipe(response)
})

server.listen(port, '127.0.0.1', () => {
  console.log(`Private log error view: http://localhost:${port}/residual-map/  (this computer only; Ctrl+C to stop)`)
})
