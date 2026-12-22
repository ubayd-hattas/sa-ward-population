// Builds public/third-party-notices.txt: the licence texts of the code that ships in out/.
// Texts are copied from node_modules at the installed versions. The exceptions are in KEPT: code that
// arrives inside another package without its licence file, so its text is kept in licences/.
import fs from 'node:fs'
import path from 'node:path'

export const NOTICES_FILE = 'third-party-notices.txt'
// What Next, React and Tailwind put in the build. MapLibre's own list comes from its source maps.
const DIRECT = ['maplibre-gl', 'next', 'react', 'react-dom', 'scheduler', '@swc/helpers', 'tailwindcss']
const MAPS = ['maplibre-gl.mjs.map', 'maplibre-gl-worker.mjs.map', 'maplibre-gl-dev.mjs.map', 'maplibre-gl-worker-dev.mjs.map']
// What Next bundles from its own dist/compiled folder, each with a licence file there. The list was
// read from the source maps of a production build.
const NEXT_COMPILED = ['process', 'react-server-dom-turbopack']
const KEPT = [
  ['core-js 3.38.1 (MIT, compiled into next)', 'core-js.txt'],
  ['whatwg-fetch (MIT, compiled into next)', 'whatwg-fetch.txt'],
  ['object-assign (MIT, compiled into next)', 'object-assign.txt'],
  ['@mapbox/whoots-js (ISC, one formula copied into maplibre-gl)', 'mapbox-whoots-js.txt'],
]
const RULE = '='.repeat(80)

/** The packages compiled into MapLibre's files, read from the source maps it ships. */
export function bundledInMapLibre(modules) {
  const names = new Set()
  for (const map of MAPS) {
    const { sources } = JSON.parse(fs.readFileSync(path.join(modules, 'maplibre-gl', 'dist', map), 'utf-8'))
    for (const source of sources) {
      const match = [...source.matchAll(/node_modules\/((?:@[^/]+\/)?[^/]+)/g)].at(-1)
      if (match) names.add(match[1])
    }
  }
  return [...names].sort()
}

function licenceText(dir, name) {
  const file = fs.readdirSync(dir).find((entry) => /^licen[cs]e(\.(txt|md))?$/i.test(entry))
  if (file) return fs.readFileSync(path.join(dir, file), 'utf-8')
  // murmurhash-js keeps its licence in the README.
  const readme = fs.readdirSync(dir).find((entry) => /^readme/i.test(entry))
  const section = readme && fs.readFileSync(path.join(dir, readme), 'utf-8').match(/^## License[\s\S]*$/im)
  if (!section) throw new Error(`${name} has no licence text in node_modules`)
  return section[0]
}

/** The whole notices file as text. */
export function noticesText(webDir) {
  const modules = path.join(webDir, 'node_modules')
  const bundled = bundledInMapLibre(modules)
  const parts = [...DIRECT, ...bundled].map((name) => {
    const dir = path.join(modules, name)
    const { version, license } = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf-8'))
    const note = bundled.includes(name) ? ', compiled into maplibre-gl' : ''
    return [`${name} ${version} (${license}${note})`, licenceText(dir, name)]
  })
  for (const name of NEXT_COMPILED) {
    const dir = path.join(modules, 'next', 'dist', 'compiled', name)
    parts.push([`${name} (MIT, compiled into next)`, licenceText(dir, name)])
  }
  for (const [title, file] of KEPT) parts.push([title, fs.readFileSync(path.join(webDir, 'licences', file), 'utf-8')])
  const intro =
    'Third-party notices\n\n' +
    'This site is built with the open source code below. Each licence covers that code only.\n' +
    "The project's own code, data and ward outlines have their own terms: see the About page.\n"
  const body = parts.map(([title, text]) => `${RULE}\n${title}\n${RULE}\n\n${text.replaceAll('\r\n', '\n').trim()}\n`)
  return [intro, ...body].join('\n')
}
