import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript module without type declarations
import { checkOut, flagFault } from '../scripts/check-out-lib.mjs'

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
  put('data/wards.json', '{"rows": []}')
  put('data/manifest.json', '{"municipal_published": false}')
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

  it('finds a ward_residuals file name and any mention of it', () => {
    put('data/ward_residuals.json', '{}')
    expect(checkOut(out).join('\n')).toMatch(/file name says ward_residuals/)
    fs.rmSync(path.join(out, 'data', 'ward_residuals.json'))
    put('index.html', '<p>ward_residuals</p>')
    expect(checkOut(out).join('\n')).toMatch(/mentions ward_residuals/)
  })

  it('finds a private path', () => {
    put('private/notes.txt', 'x')
    expect(checkOut(out).join('\n')).toMatch(/private/)
  })

  it('allows municipality codes in a page, now that municipal results are public (W13)', () => {
    put('municipalities/index.html', '<html><title>2022</title><td>WC011</td></html>')
    expect(checkOut(out)).toEqual([])
  })

  it('allows the public file names in prose, such as the downloads page', () => {
    put('downloads/index.html', '<a href="https://example.org/ward_estimates_2022.csv">ward_estimates_2022.csv</a>')
    expect(checkOut(out)).toEqual([])
  })

  it.each([
    ['page.html', '<p>estimate_constrained</p>'],
    ['data/wards.json', '{"columns": ["estimate_constrained"]}'],
    ['chunk.js', 'var a = "ward_estimates_constrained_2022"'],
  ])('refuses any mention of the constrained estimate in %s (W14)', (name, text) => {
    put(name, text)
    expect(checkOut(out).join('\n')).toContain('mentions constrained')
  })

  it('refuses a file name that says constrained (W14)', () => {
    put('data/ward_estimates_constrained_2022.txt', 'x')
    expect(checkOut(out).join('\n')).toContain('file name says constrained')
  })

  it.each([
    'ward_estimates_2022.csv',
    'data/ward_estimates_2022.parquet',
    'municipality_estimates_2022.csv',
    'api-static/v1/wards/10101001.json',
    'LICENSE-DATA.md',
  ])('refuses the release file %s: the site links to it and hosts none', (name) => {
    put(name, 'x')
    expect(checkOut(out).join('\n')).toMatch(/release file is not hosted here|file type is not allowed|no JSON file is allowed/)
  })

  it.each(['schema.json', 'manifest.json'])('refuses %s outside out/data', (name) => {
    put(name, '{}')
    expect(checkOut(out).join('\n')).toContain('no JSON file is allowed')
  })

  it('refuses a release-private path part and any mention of it', () => {
    put('release-private/v0.9.0/x.txt', 'x')
    expect(checkOut(out).join('\n')).toContain('path has a private part')
    fs.rmSync(path.join(out, 'release-private'), { recursive: true })
    put('about/index.html', '<p>data/release-private/v0.9.0</p>')
    expect(checkOut(out).join('\n')).toContain('mentions release-private')
  })

  it('finds a mention of the private map ward table', () => {
    put('page.html', '<p>private-map/ward_estimates.json</p>')
    expect(checkOut(out).join('\n')).toContain('mentions ward_estimates')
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

  it('wants exactly the manifest and the ward index when municipal files are withheld (W17)', () => {
    put('data/schema.json', '{}')
    expect(checkOut(out).join('\n')).toMatch(/exactly/)
  })

  it('refuses a municipal index in a withheld release', () => {
    put('data/municipalities.json', '{}')
    expect(checkOut(out).join('\n')).toMatch(/exactly data\/manifest\.json and data\/wards\.json/)
  })

  it('wants the municipal index when the manifest says published', () => {
    put('data/manifest.json', '{"municipal_published": true}')
    expect(checkOut(out).join('\n')).toMatch(/exactly/)
    put('data/municipalities.json', '{"rows": []}')
    expect(checkOut(out)).toEqual([])
  })

  it('refuses an out/ with no ward index', () => {
    fs.rmSync(path.join(out, 'data', 'wards.json'))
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
    'outlines/WC.geojson',
    'data/WC.geojson',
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

  it.each([
    'map/index.html',
    'map-worker/w.mjs',
    'private-map/x.txt',
    'a/b/map/c.html',
    'a/Private-Map/c.txt',
    'outlines/index.json',
    'a/Outlines/WC.txt',
  ])(
    'refuses the private-map path %s',
    (name) => {
      put(name, 'x')
      expect(checkOut(out).join('\n')).toContain('private-map part')
    },
  )

  it.each([
    ['page.html', '<script>import("maplibre-gl")</script>', 'mentions maplibre'],
    ['chunk.js', 'var a="MapLibre"', 'mentions maplibre'],
    ['worker.mjs', 'var a="maplibre"', 'mentions maplibre'],
    ['page.html', 'NEXT_PUBLIC_PRIVATE_MAP', 'private-map flag'],
    ['page.txt', 'Private view: contains MDB ward geometry, do not publish', 'private banner text'],
    ['chunk.js', 'var g={type:"Polygon",coordinates:[[[1,2]]]}', 'unquoted coordinates list'],
    ['chunk.js', 'var g={coordinates : [1]}', 'unquoted coordinates list'],
    ['page.html', '<p>fetch /private-map/outlines/WC</p>', 'private-map data folder'],
    ['chunk.js', 'fetch("x/outlines/index.json")', 'outline index'],
  ])('refuses %s holding %s', (name, text, why) => {
    put(name, text)
    expect(checkOut(out).join('\n')).toContain(why)
  })

  it('still allows the public prose "its coordinates"', () => {
    put('method/index.html', '<p>A ward is a place, not its coordinates.</p>')
    expect(checkOut(out)).toEqual([])
  })
})

describe('the private-map flag', () => {
  const WEB = path.join(__dirname, '..')

  it('is a fault in any non-empty value', () => {
    expect(flagFault({})).toBeNull()
    expect(flagFault({ NEXT_PUBLIC_PRIVATE_MAP: '' })).toBeNull()
    for (const value of ['1', '0', 'true']) {
      expect(flagFault({ NEXT_PUBLIC_PRIVATE_MAP: value })).toMatch(/stale/)
    }
  })

  it('makes check-out.mjs exit 1 even when out/ is clean', () => {
    const run = spawnSync(process.execPath, ['scripts/check-out.mjs'], {
      cwd: WEB,
      env: { ...process.env, NEXT_PUBLIC_PRIVATE_MAP: '1' },
      encoding: 'utf-8',
    })
    expect(run.status).toBe(1)
    expect(run.stderr).toContain('NEXT_PUBLIC_PRIVATE_MAP is set')
  })

  it('makes clean-out.mjs exit 1 and leaves out/ alone', () => {
    const marker = path.join(WEB, 'out', 'keep-me-marker.txt')
    const existed = fs.existsSync(path.join(WEB, 'out'))
    if (existed) fs.writeFileSync(marker, 'x')
    const run = spawnSync(process.execPath, ['scripts/clean-out.mjs'], {
      cwd: WEB,
      env: { ...process.env, NEXT_PUBLIC_PRIVATE_MAP: '1' },
      encoding: 'utf-8',
    })
    expect(run.status).toBe(1)
    if (existed) {
      expect(fs.existsSync(marker)).toBe(true)
      fs.rmSync(marker)
    }
  })
})
