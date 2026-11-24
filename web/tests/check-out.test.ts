import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript module without type declarations
import { checkOut } from '../scripts/check-out-lib.mjs'

let out: string

const GOOD_HEADERS = JSON.stringify({
  headers: [{ source: '/(.*)', headers: [{ key: 'X-Robots-Tag', value: 'noindex' }] }],
})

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
  put('vercel.json', GOOD_HEADERS)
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

  it('finds a Western Cape municipality code anywhere in a text file (W11)', () => {
    put('index.html', '<html><title>2022</title><td>WC011</td></html>')
    expect(checkOut(out).join('\n')).toContain('municipality code (WC011)')
  })

  it.each([
    'geometry',
    'coordinates',
    'ward_code',
    'ward_id',
    'muni_code',
    'muni_name',
    'municipality_code',
    'municipality_name',
  ])('finds a %s key', (key) => {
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
    'private-map/wards_wc_simplified.geojson',
    'data/wards_wc_simplified.geojson',
  ])('refuses %s anywhere in out/', (name) => {
    put(name, 'x')
    expect(checkOut(out).join('\n')).toContain(`${name}: file type is not allowed`)
  })

  it('allows exactly one headers-only vercel.json at the root', () => {
    put('vercel.json', '{"headers": []}')
    expect(checkOut(out)).toEqual([])
  })

  it('requires out/vercel.json to exist', () => {
    fs.rmSync(path.join(out, 'vercel.json'))
    expect(checkOut(out).join('\n')).toContain('vercel.json is missing from out/')
  })

  it.each([
    ['null', 'null'],
    ['an array', '[]'],
    ['headers as text', '{"headers":"oops"}'],
    ['a rule that is not an object', '{"headers":["x"]}'],
    ['a rule with no source', '{"headers":[{"headers":[{"key":"a","value":"b"}]}]}'],
    ['a rule with extra keys', '{"headers":[{"source":"/","headers":[],"destination":"/x"}]}'],
    ['a non-string value', '{"headers":[{"source":"/","headers":[{"key":"a","value":1}]}]}'],
    ['a pair with no key', '{"headers":[{"source":"/","headers":[{"value":"b"}]}]}'],
  ])('refuses a vercel.json with %s', (_name, body) => {
    put('vercel.json', body)
    expect(checkOut(out).join('\n')).toMatch(/vercel\.json: (top level|headers)/)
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
