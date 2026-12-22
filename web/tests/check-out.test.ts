import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript module without type declarations
import { checkOut, flagFault } from '../scripts/check-out-lib.mjs'

let out: string

const FIXTURES = path.join(__dirname, '..', 'fixtures')
const OUTLINES = path.join(FIXTURES, 'map-synthetic', 'outlines')
const LIBRARY = path.join(__dirname, '..', 'node_modules', 'maplibre-gl', 'dist')
const PROVINCES = ['WC', 'WC', 'WC', 'WC', 'EC', 'NC', 'FS', 'KZN', 'NW', 'GT', 'MP', 'LIM']
const WARDS = JSON.stringify({
  release_version: 'synthetic-0.0.0',
  columns: [
    'ward_id', 'ward_number', 'municipality_code', 'district_code', 'province_code',
    'estimate', 'interval_low', 'interval_high', 'reference_population', 'difference_pct',
  ],
  municipalities: { SYN1: 'Synthetic Municipality 1' },
  rows: PROVINCES.map((code, i) => [`999000${String(i + 1).padStart(2, '0')}`, '1', 'SYN1', 'DC1', code, 1, 1, 1, 1, 0]),
})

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
  put('data/wards.json', WARDS)
  put('map-worker/maplibre-gl-worker.mjs', fs.readFileSync(path.join(LIBRARY, 'maplibre-gl-worker.mjs'), 'utf-8'))
  fs.cpSync(OUTLINES, path.join(out, 'outlines'), { recursive: true })
  put('data/manifest.json', '{"municipal_published": false}')
  put('vercel.json', GOOD_HEADERS)
  put('third-party-notices.txt', 'Licence texts')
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
    ['data/wards.json', WARDS.replace('{', '{"columns": ["estimate_constrained"],')],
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
    put('release-private/v1.0.0/x.txt', 'x')
    expect(checkOut(out).join('\n')).toContain('path has a private part')
    fs.rmSync(path.join(out, 'release-private'), { recursive: true })
    put('about/index.html', '<p>data/release-private/v1.0.0</p>')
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
    expect(checkOut(out).join('\n')).toMatch(/municipalities\.json: its keys are not exactly/)
    put('data/municipalities.json', JSON.stringify({
      release_version: 'synthetic-0.0.0',
      columns: ['municipality_code', 'municipality_name', 'estimate', 'interval_low', 'interval_high', 'reference_population'],
      rows: [['SYN1', 'Synthetic Municipality 1', 3, 1, 9, 4]],
    }))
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
    'WC.geojson',
    'map/WC.geojson',
    'outlines/old/WC.geojson',
    'data/WC.geojson',
    'outlines/wards.topojson',
    'wards.zip',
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

  it('allows the map route, its library and its worker', () => {
    put('map/index.html', '<html><title>2022</title></html>')
    put('_next/static/chunks/a.js', 'import("maplibre-gl"); var a={coordinates:b}, c=["get","ward_id"]')
    expect(checkOut(out)).toEqual([])
  })

  it.each(['private-map/x.txt', 'a/Private-Map/c.txt', 'residual-map/index.html', 'private/a.html', 'out-private/a.html', 'public-private/a.txt', 'residuals/a.txt'])(
    'refuses the private path %s',
    (name) => {
      put(name, 'x')
      expect(checkOut(out).join('\n')).toContain('path has a private part')
    },
  )

  it.each([
    'a.geojsonl', 'a.ndjson', 'WC.geojson.gz', 'a.xml', 'a.gml', 'a.wkt', 'a.tsv', 'page.HTML', 'noextension', 'a.js.map', 'a.png',
  ])('refuses the file type of %s', (name) => {
    put(name, 'x')
    expect(checkOut(out).join('\n')).toContain(`${name}: file type is not allowed`)
  })

  it('refuses another field, column or value in the ward index', () => {
    const index = JSON.parse(WARDS)
    put('data/wards.json', JSON.stringify({ ...index, errors: [] }))
    expect(checkOut(out).join('\n')).toContain('wards.json: its keys are not exactly')
    put('data/wards.json', JSON.stringify({ ...index, columns: [...index.columns, 'x'] }))
    expect(checkOut(out).join('\n')).toContain('wards.json: its columns are not exactly')
    put('data/wards.json', JSON.stringify({ ...index, rows: index.rows.map((r: unknown[]) => [...r, 0.2]) }))
    expect(checkOut(out).join('\n')).toContain('a row does not have 10 values')
  })

  it('refuses a build without the licence texts', () => {
    fs.rmSync(path.join(out, 'third-party-notices.txt'))
    expect(checkOut(out).join('\n')).toMatch(/third-party-notices\.txt is missing/)
    put('third-party-notices.txt', '')
    expect(checkOut(out).join('\n')).toMatch(/third-party-notices\.txt is missing/)
  })

  it('refuses a second file beside the worker, and a missing worker', () => {
    put('map-worker/other.mjs', 'x')
    expect(checkOut(out).join('\n')).toContain('only map-worker/maplibre-gl-worker.mjs is allowed')
    fs.rmSync(path.join(out, 'map-worker'), { recursive: true })
    expect(checkOut(out).join('\n')).toContain('maplibre-gl-worker.mjs is missing')
  })

  it.each([
    ['page.html', 'NEXT_PUBLIC_PRIVATE_MAP', 'private-map flag'],
    ['page.txt', 'Private view: per-ward log errors', 'private banner text'],
    ['page.html', '<p>fetch /private-map/x</p>', 'private-map data folder'],
    ['page.html', '<a href="/residual-map/">x</a>', 'private residual route'],
    ['chunk.js', 'var a="Held-out log error of the model"', 'private log error view'],
    ['chunk.js', 'var g={type:"Polygon",coordinates:[[[1,2]]]}', 'list of coordinates'],
    ['chunk.js', 'var g={coordinates : [[1.5,2]]}', 'list of coordinates'],
    ['chunk.js', 'var ring=[[28.0137,-26.6524],[28.0125,-26.6591]]', 'point in South Africa'],
    ['page.html', '<script>[-33.92, 18.42]</script>', 'point in South Africa'],
    ['chunk.js', 'var ring=[28.0137,-26.6524,28.0125,-26.6591]', 'point in South Africa'],
    ['page.html', '<p>POLYGON((28.0137 -26.6524, 28.0125 -26.6591))</p>', 'geometry written as text'],
    ['chunk.js', 'var p={lng:28.0137,lat:-26.6524}', 'geometry written as text'],
    ['chunk.js', 'var w={log_error:0.2}', 'log error field'],
  ])('refuses %s holding %s', (name, text, why) => {
    put(name, text)
    expect(checkOut(out).join('\n')).toContain(why)
  })

  it('trusts a MapLibre file only when it is unchanged', () => {
    const name = '_next/static/media/maplibre-gl-dev.abc123.mjs'
    const text = fs.readFileSync(path.join(LIBRARY, 'maplibre-gl-dev.mjs'), 'utf-8')
    put(name, text)
    expect(checkOut(out)).toEqual([])
    put(name, `${text}\nvar estimate_constrained=1`)
    expect(checkOut(out).join('\n')).toContain('mentions constrained')
    put(name, text)
    put('map-worker/maplibre-gl-worker.mjs', '// changed')
    expect(checkOut(out).join('\n')).toContain('is not the installed maplibre-gl worker')
  })

  it("ignores MapLibre's getConstrainedCamera and no other use of the word", () => {
    put('chunk.js', 'x.getConstrainedCamera(1)')
    expect(checkOut(out)).toEqual([])
    put('chunk.js', 'x.getConstrainedCamera(1);y.constrained')
    expect(checkOut(out).join('\n')).toContain('mentions constrained')
  })

  const outlineFile = (code: string) => path.join(out, 'outlines', `${code}.geojson`)
  /** Change one outline file, keeping the index's byte count right. */
  function change(code: string, edit: (data: any) => void): void {
    const data = JSON.parse(fs.readFileSync(outlineFile(code), 'utf-8'))
    edit(data)
    const text = JSON.stringify(data)
    fs.writeFileSync(outlineFile(code), text)
    const indexFile = path.join(out, 'outlines', 'index.json')
    const index = JSON.parse(fs.readFileSync(indexFile, 'utf-8'))
    index.provinces.find((p: any) => p.province === code).bytes = Buffer.byteLength(text)
    fs.writeFileSync(indexFile, JSON.stringify(index))
  }

  it('wants exactly the nine outline files and their index', () => {
    put('outlines/ZZ.geojson', '{}')
    expect(checkOut(out).join('\n')).toMatch(/ZZ\.geojson: file type is not allowed[\s\S]*should hold exactly/)
    fs.rmSync(path.join(out, 'outlines'), { recursive: true })
    expect(checkOut(out).join('\n')).toContain('does not exist')
  })

  it.each<[string, (data: any) => void, RegExp]>([
    ['an extra ward property', (d) => (d.features[0].properties.log_error = 0.1), /properties: has an extra key: log_error/],
    ['an extra top-level key', (d) => (d.private_notice = 'x'), /extra key: private_notice/],
    ['no credit', (d) => (d.credit = 'x'), /does not credit/],
    ['no notice', (d) => delete d.notice, /has no notice/],
    ['a private note as its notice', (d) => (d.notice = 'PRIVATE. do not publish'), /notice that is not one of the known texts/],
    ['another source', (d) => (d.source = 'https://example.org/'), /another source link/],
    ['an object as its name', (d) => (d.name = { log_error: 1 }), /unknown name/],
    ['a finer tolerance', (d) => (d.tolerance_m = 10), /below 250 m/],
    ['unrounded points', (d) => (d.features[0].geometry.coordinates[0][0][0] = 28.01234567), /more than 4 decimals/],
    ['a point outside the country', (d) => (d.features[0].geometry.coordinates[0][0] = [0, 51]), /outside South Africa/],
    ['2016 boundaries', (d) => (d.features[0].properties.boundary_year = 2016), /not on 2020/],
    ['a dot instead of a polygon', (d) => (d.features[0].geometry.type = 'Point'), /not a polygon/],
    ['a ward the site does not list', (d) => (d.features[0].properties.ward_id = '12345678'), /not a ward on the site/],
    ['a ward of another province', (d) => (d.features[0].properties.ward_id = '99900001'), /belongs to WC|appears twice/],
    ['a dropped ward', (d) => d.features.pop(), /0 outlines, the index says 1/],
  ])('refuses an outline file with %s', (_name, edit, why) => {
    change('GT', edit)
    expect(checkOut(out).join('\n')).toMatch(why)
  })

  it('accepts bounding boxes with decimals in the index, and nothing more than a box', () => {
    const file = path.join(out, 'outlines', 'index.json')
    const index = JSON.parse(fs.readFileSync(file, 'utf-8'))
    index.provinces[0].bounds = [17.7574, -34.8342, 24.2229, -30.4302]
    fs.writeFileSync(file, JSON.stringify(index))
    expect(checkOut(out)).toEqual([])
    index.provinces[0].bounds = [17.7574, -34.8342, 24.2229, -30.4302, 18.1234, -33.1234]
    fs.writeFileSync(file, JSON.stringify(index))
    expect(checkOut(out).join('\n')).toMatch(/bad file name or bounds/)
  })

  it('refuses a repeated geometry key that hides unrounded points', () => {
    const text = fs.readFileSync(outlineFile('GT'), 'utf-8')
    const hidden = text.replace('"geometry":', '"geometry":{"type":"Polygon","coordinates":[[[28.01234567,-26.2]]]},"geometry":')
    fs.writeFileSync(outlineFile('GT'), hidden)
    expect(checkOut(out).join('\n')).toMatch(/2 shapes for 1 wards/)
  })

  it('refuses an outline file that does not match its index entry, or is too large', () => {
    fs.appendFileSync(outlineFile('GT'), ' ')
    expect(checkOut(out).join('\n')).toMatch(/GT: \d+ bytes, the index says/)
    change('GT', (d) => (d.name = 'x'.repeat(750_001)))
    expect(checkOut(out).join('\n')).toMatch(/above 750000/)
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
