import fs from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript module without type declarations
import { NOTICES_FILE, bundledInMapLibre, noticesText } from '../scripts/notices-lib.mjs'

const WEB = path.join(__dirname, '..')
const read = (file: string) => fs.readFileSync(path.join(WEB, file), 'utf-8').replaceAll('\r\n', '\n')

// The licences of the bundled code ask for their text to travel with it.
describe('the third-party notices', () => {
  it('match the installed packages (run `npm run notices` after a dependency changes)', () => {
    expect(read(`public/${NOTICES_FILE}`)).toBe(noticesText(WEB))
  })

  it('hold the full MapLibre licence, with the Mapbox notice inside it', () => {
    const text = read(`public/${NOTICES_FILE}`)
    expect(text).toContain(read('node_modules/maplibre-gl/LICENSE.txt').trim())
    expect(text).toMatch(/Copyright \(c\) 2020, Mapbox/)
  })

  it('name every package compiled into MapLibre', () => {
    const names = bundledInMapLibre(path.join(WEB, 'node_modules'))
    expect(names).toContain('earcut')
    const text = read(`public/${NOTICES_FILE}`)
    for (const name of names) expect(text).toContain(`\n${name} `)
  })

  it('are linked from the About page', () => {
    expect(read('src/components/AboutView.tsx')).toContain(`href="/${NOTICES_FILE}"`)
  })
})
