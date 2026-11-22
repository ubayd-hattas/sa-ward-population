import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript module without type declarations
import { checkOut } from '../scripts/check-out-lib.mjs'

let out: string

function put(relative: string, text: string): void {
  const file = path.join(out, relative)
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, text)
}

beforeEach(() => {
  out = fs.mkdtempSync(path.join(os.tmpdir(), 'pilot-out-'))
  put('index.html', '<html><title>2022</title></html>')
  put('data/results.json', '{"wards": 406}')
  put('data/manifest.json', '{"files": {}}')
})

afterEach(() => {
  fs.rmSync(out, { recursive: true, force: true })
})

describe('checkOut', () => {
  it('passes a clean folder', () => {
    expect(checkOut(out)).toEqual([])
  })

  it('reports a folder that was not built', () => {
    expect(checkOut(path.join(out, 'missing'))).toHaveLength(1)
  })

  it('finds a ward_estimates file name', () => {
    put('data/ward_estimates.json', '{}')
    expect(checkOut(out).join('\n')).toMatch(/ward_estimates/)
  })

  it('finds a private path', () => {
    put('private/notes.txt', 'x')
    expect(checkOut(out).join('\n')).toMatch(/private/)
  })

  it.each(['geometry', 'coordinates', 'ward_code', 'ward_id'])('finds a %s key', (key) => {
    put('chunk.js', `var a = {"${key}": 1}`)
    expect(checkOut(out).join('\n')).toContain(`${key} key`)
  })

  it('finds an escaped key inside a script string', () => {
    put('page.txt', 'x:{\\"geometry\\":{}}')
    expect(checkOut(out).join('\n')).toContain('geometry key')
  })

  it('does not mind the word coordinates in plain text', () => {
    put('method.html', '<p>no names or coordinates</p>')
    expect(checkOut(out)).toEqual([])
  })

  it('wants exactly two data files', () => {
    put('data/schema.json', '{}')
    expect(checkOut(out).join('\n')).toMatch(/exactly/)
  })

  it.each([
    'wards.geojson',
    'tiles/wards.pmtiles',
    'wards.fgb',
    'wards.csv',
    'table.parquet',
    'wards.shp',
    'wards.gpkg',
    'chart.svg',
    'deep/er/WARDS.GeoJSON',
  ])('refuses %s anywhere in out/', (name) => {
    put(name, 'x')
    expect(checkOut(out).join('\n')).toContain(`${name}: file type is not allowed`)
  })

  it('allows exactly one headers-only vercel.json at the root', () => {
    put('vercel.json', '{"headers": []}')
    expect(checkOut(out)).toEqual([])
  })

  it('refuses a vercel.json that is not at the root', () => {
    put('about/vercel.json', '{"headers": []}')
    expect(checkOut(out).join('\n')).toContain('only out/vercel.json is allowed')
  })

  it('refuses a vercel.json with rewrites or redirects', () => {
    put('vercel.json', '{"headers": [], "rewrites": []}')
    expect(checkOut(out).join('\n')).toContain('keys other than headers: rewrites')
  })

  it('refuses any other JSON file outside out/data', () => {
    put('extra.json', '{}')
    expect(checkOut(out).join('\n')).toContain('extra.json: no JSON file is allowed')
  })

  it('still allows inline SVG inside a page', () => {
    put('about/index.html', '<svg viewBox="0 0 1 1"><path d="M0 0L1 1"/></svg>')
    expect(checkOut(out)).toEqual([])
  })
})
