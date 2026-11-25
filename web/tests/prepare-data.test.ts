import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript module without type declarations
import { PrepareDataError, isPrivatePath, prepareData } from '../scripts/prepare-data-lib.mjs'

const FIXTURE_DIR = path.join(__dirname, '..', 'fixtures', 'pilot-synthetic')

let work: string

beforeEach(() => {
  work = fs.mkdtempSync(path.join(os.tmpdir(), 'pilot-prepare-'))
})

afterEach(() => {
  fs.rmSync(work, { recursive: true, force: true })
})

function writeRelease(dir: string, overrides: Record<string, unknown> = {}): void {
  fs.mkdirSync(dir, { recursive: true })
  const results = { title: 'x 2022', coverage_by_district: [{ wards: 5 }], ...overrides }
  fs.writeFileSync(path.join(dir, 'results.json'), JSON.stringify(results))
  fs.writeFileSync(
    path.join(dir, 'manifest.json'),
    JSON.stringify({
      model_version: 'v',
      files: { 'results.json': 'a' },
      private_files: { 'private/ward_estimates.json': 'b' },
    }),
  )
}

describe('isPrivatePath', () => {
  it('flags any path part called private, in either slash style and any case', () => {
    expect(isPrivatePath('a/private/b')).toBe(true)
    expect(isPrivatePath('a\\Private\\b')).toBe(true)
    expect(isPrivatePath('release/private')).toBe(true)
    expect(isPrivatePath('release/privateer')).toBe(false)
    expect(isPrivatePath('release/pilot-0.1.0')).toBe(false)
  })
})

describe('prepareData', () => {
  it('refuses a release folder under private/', () => {
    const source = path.join(work, 'release', 'private')
    writeRelease(source)
    expect(() =>
      prepareData({
        sourceDir: source,
        fixtureDir: FIXTURE_DIR,
        destDir: path.join(work, 'dest'),
        useFixture: false,
      }),
    ).toThrow(PrepareDataError)
    expect(fs.existsSync(path.join(work, 'dest'))).toBe(false)
  })

  it('refuses a folder nested somewhere below private/', () => {
    const source = path.join(work, 'private', 'pilot-0.1.0')
    writeRelease(source)
    expect(() =>
      prepareData({
        sourceDir: source,
        fixtureDir: FIXTURE_DIR,
        destDir: path.join(work, 'dest'),
        useFixture: false,
      }),
    ).toThrow(/private/)
  })

  it('copies only results.json and manifest.json, and drops private_files from the manifest', () => {
    const source = path.join(work, 'release')
    writeRelease(source)
    fs.mkdirSync(path.join(source, 'private'))
    fs.writeFileSync(path.join(source, 'private', 'ward_estimates.json'), '{"wards":[]}')
    fs.writeFileSync(path.join(source, 'schema.json'), '{}')
    const dest = path.join(work, 'dest')
    prepareData({ sourceDir: source, fixtureDir: FIXTURE_DIR, destDir: dest, useFixture: false })
    expect(fs.readdirSync(dest).sort()).toEqual(['manifest.json', 'results.json'])
    const manifest = JSON.parse(fs.readFileSync(path.join(dest, 'manifest.json'), 'utf-8'))
    expect(manifest.private_files).toBeUndefined()
    expect(JSON.stringify(manifest)).not.toContain('ward_estimates')
  })

  it('removes files left in the destination by an earlier run', () => {
    const source = path.join(work, 'release')
    writeRelease(source)
    const dest = path.join(work, 'dest')
    fs.mkdirSync(dest)
    fs.writeFileSync(path.join(dest, 'ward_estimates.json'), '{}')
    prepareData({ sourceDir: source, fixtureDir: FIXTURE_DIR, destDir: dest, useFixture: false })
    expect(fs.existsSync(path.join(dest, 'ward_estimates.json'))).toBe(false)
  })

  const refusedCases: [string, Record<string, unknown>][] = [
    ['a list of wards', { wards: [{ population: 5 }] }],
    ['a ward_code key', { row: { ward_code: 'x' } }],
    ['a ward_id key', { row: { ward_id: 'x' } }],
    ['a key in other case, Ward_Code', { Ward_Code: 'x' }],
    ['a camelCase key, wardCode', { row: { wardCode: 'x' } }],
    ['a geometry key', { shape: { geometry: {} } }],
    ['a coordinates key', { shape: { coordinates: [1, 2] } }],
    ['an 8-digit key', { '19100001': 5 }],
    ['an 8-digit string value', { note: 'see 19100001 for detail' }],
    ['a WKT POLYGON string', { shape: 'POLYGON ((0 0, 1 1, 1 0, 0 0))' }],
    ['a WKT MULTIPOLYGON string', { shape: ' multipolygon (((0 0, 1 1, 1 0, 0 0)))' }],
    ['a muni_code key', { row: { muni_code: 'CPT' } }],
    ['a muni_name key', { row: { muni_name: 'x' } }],
    ['a municipality_code key', { row: { municipality_code: 'CPT' } }],
    ['a camelCase municipalityName key', { row: { municipalityName: 'x' } }],
    ['a WC0xx municipality code value', { note: 'WC011' }],
    ['a WC0xx municipality code key', { WC024: 1 }],
  ]

  it.each(['coverage_by_municipality', 'municipal_by_district', 'municipal_coverage_by_district'])(
    'refuses an extra top-level key in results.json, %s',
    (key) => {
      const source = path.join(work, 'release')
      writeRelease(source, { [key]: [{ inside: 1 }] })
      expect(() =>
        prepareData({
          sourceDir: source,
          fixtureDir: FIXTURE_DIR,
          destDir: path.join(work, 'dest'),
          useFixture: false,
        }),
      ).toThrow(new RegExp(`unexpected top-level keys ${key}`))
    },
  )

  it('names the unexpected top-level key', () => {
    const source = path.join(work, 'release')
    writeRelease(source, { municipal_coverage_by_district: [] })
    expect(() =>
      prepareData({
        sourceDir: source,
        fixtureDir: FIXTURE_DIR,
        destDir: path.join(work, 'dest'),
        useFixture: false,
      }),
    ).toThrow(/unexpected top-level keys municipal_coverage_by_district/)
  })

  it('refuses an extra top-level key in the manifest too', () => {
    const source = path.join(work, 'release')
    writeRelease(source)
    const manifest = path.join(source, 'manifest.json')
    const document = JSON.parse(fs.readFileSync(manifest, 'utf-8'))
    fs.writeFileSync(manifest, JSON.stringify({ ...document, municipalities: ['x'] }))
    expect(() =>
      prepareData({
        sourceDir: source,
        fixtureDir: FIXTURE_DIR,
        destDir: path.join(work, 'dest'),
        useFixture: false,
      }),
    ).toThrow(/manifest\.json: unexpected top-level keys municipalities/)
  })

  it.each(refusedCases)('refuses a results file with %s', (_label, bad) => {
    const source = path.join(work, 'release')
    // Nested under an allowed key, so the content scan is what refuses it, not the key list.
    writeRelease(source, { baselines: [bad] })
    expect(() =>
      prepareData({
        sourceDir: source,
        fixtureDir: FIXTURE_DIR,
        destDir: path.join(work, 'dest'),
        useFixture: false,
      }),
    ).toThrow(PrepareDataError)
    expect(fs.existsSync(path.join(work, 'dest'))).toBe(false)
  })

  it('removes private_files wherever it is nested, in either file', () => {
    const source = path.join(work, 'release')
    writeRelease(source, {
      baselines: [{ b: [{ private_files: { 'private/ward_estimates.json': 'h' } }] }],
    })
    const dest = path.join(work, 'dest')
    prepareData({ sourceDir: source, fixtureDir: FIXTURE_DIR, destDir: dest, useFixture: false })
    for (const name of ['results.json', 'manifest.json']) {
      const text = fs.readFileSync(path.join(dest, name), 'utf-8')
      expect(text).not.toContain('private_files')
      expect(text).not.toContain('ward_estimates')
    }
  })

  it('does not mistake a file hash for a ward code', () => {
    const source = path.join(work, 'release')
    writeRelease(source, { model_version: 'ab12345678cd'.repeat(6).slice(0, 64) })
    expect(() =>
      prepareData({
        sourceDir: source,
        fixtureDir: FIXTURE_DIR,
        destDir: path.join(work, 'dest'),
        useFixture: false,
      }),
    ).not.toThrow()
  })

  it('accepts a wards count, which results.json uses for wards scored', () => {
    const source = path.join(work, 'release')
    writeRelease(source)
    expect(() =>
      prepareData({
        sourceDir: source,
        fixtureDir: FIXTURE_DIR,
        destDir: path.join(work, 'dest'),
        useFixture: false,
      }),
    ).not.toThrow()
  })

  it('uses the fixture, and ignores the release folder, when useFixture is set', () => {
    const dest = path.join(work, 'dest')
    const used = prepareData({
      sourceDir: path.join(work, 'does-not-exist'),
      fixtureDir: FIXTURE_DIR,
      destDir: dest,
      useFixture: true,
    })
    expect(used).toBe(path.resolve(FIXTURE_DIR))
    const results = JSON.parse(fs.readFileSync(path.join(dest, 'results.json'), 'utf-8'))
    expect(results.model_version).toBe('synthetic-fixture')
  })

  it('says how to fix a missing folder', () => {
    expect(() =>
      prepareData({
        sourceDir: path.join(work, 'nope'),
        fixtureDir: FIXTURE_DIR,
        destDir: path.join(work, 'dest'),
        useFixture: false,
      }),
    ).toThrow(/PILOT_USE_FIXTURE=1/)
  })

  it('refuses a results file that is not JSON', () => {
    const source = path.join(work, 'release')
    writeRelease(source)
    fs.writeFileSync(path.join(source, 'results.json'), '{not json')
    expect(() =>
      prepareData({
        sourceDir: source,
        fixtureDir: FIXTURE_DIR,
        destDir: path.join(work, 'dest'),
        useFixture: false,
      }),
    ).toThrow(/not valid JSON/)
  })
})
