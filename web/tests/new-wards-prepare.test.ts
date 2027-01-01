import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  CSV_FILES,
  README_FILE,
  SOURCE_FILE,
  WARD_FILE,
  buildNewWards,
  prepareNewWards,
  // @ts-expect-error plain JavaScript module without type declarations
} from '../scripts/new-wards-lib.mjs'

const FIXTURE = path.join(__dirname, '..', 'fixtures', 'new-wards-synthetic')
let work: string
let release: string

beforeEach(() => {
  work = fs.mkdtempSync(path.join(os.tmpdir(), 'new-wards-'))
  release = path.join(work, 'release')
  fs.cpSync(FIXTURE, release, { recursive: true })
})
afterEach(() => {
  fs.rmSync(work, { recursive: true, force: true })
})

function editManifest(change: (m: Record<string, unknown>) => void): void {
  const file = path.join(release, 'manifest.json')
  const manifest = JSON.parse(fs.readFileSync(file, 'utf-8'))
  change(manifest)
  fs.writeFileSync(file, JSON.stringify(manifest))
}

/** Change a CSV and record its new hash, so the row checks are what refuses it. */
function editCsv(name: string, change: (text: string) => string): void {
  const file = path.join(release, name)
  const before = fs.readFileSync(file, 'utf-8')
  const after = change(before)
  expect(after).not.toBe(before)
  fs.writeFileSync(file, after)
  editManifest((m) => {
    const files = m.files as Record<string, { sha256: string }>
    files[name]!.sha256 = createHash('sha256').update(after).digest('hex')
  })
}

const swap = (from: string, to: string) => (text: string) => text.replace(from, to)

describe('buildNewWards', () => {
  it('reads the fixture, which covers every basis, both notes and a weak province', () => {
    const { data } = buildNewWards(FIXTURE, null)
    const column = (name: string) => data.rows.map((r: unknown[]) => r[data.columns.indexOf(name)])
    expect(data.rows).toHaveLength(8)
    expect(data.sources).toHaveLength(10)
    expect(new Set(column('basis'))).toEqual(new Set(['unchanged', 'moved_whole', 'split']))
    expect(new Set(column('model_note'))).toEqual(new Set([null, 'not_run', 'spans_folds']))
    expect(column('very_uncertain')).toContain(true)
    expect(column('carried_2022')).toContain(0)
    expect(data.weak_province_coverage).toEqual({ NC: 0.687 })
  })

  it('writes an empty field as null', () => {
    const { data } = buildNewWards(FIXTURE, null)
    expect(data.rows[0]).toEqual([
      '99901001', 1, 'SYN1', 'Alpha (invented)', 'WC', 5200, null, null, 'unchanged', false, 4900, 3800, 6400, null,
    ])
  })

  it('wants one row per ward from a real release', () => {
    expect(() => buildNewWards(FIXTURE)).toThrow(/4485/)
  })

  it('refuses a file that differs from its recorded SHA-256', () => {
    fs.appendFileSync(path.join(release, SOURCE_FILE), '\n')
    expect(() => buildNewWards(release, null)).toThrow(/SHA-256/)
  })

  it.each([...CSV_FILES, README_FILE, 'manifest.json'])('refuses a release without %s', (name) => {
    fs.rmSync(path.join(release, name))
    expect(() => buildNewWards(release, null)).toThrow(/Missing/)
  })

  it.each([
    ['version', (m: Record<string, unknown>) => delete m.version, /version/],
    ['created_utc', (m: Record<string, unknown>) => delete m.created_utc, /created_utc/],
    ['row count', (m: Record<string, unknown>) => (m.rows = 9), /manifest says 9/],
    ['file hash', (m: Record<string, unknown>) => (m.files = {}), /no SHA-256/],
    ['file row count', (m: Record<string, unknown>) => (m.files as Record<string, { rows: number }>)['new_wards_sources.csv']!.rows = 3, /says 3 for it/],
    ['weak province', (m: Record<string, unknown>) => (m.weak_provinces = ['XX']), /weak_provinces/],
    ['small-ward share', (m: Record<string, unknown>) => (m.small_wards = { under: 5000, coverage: 0.9 }), /small_wards/],
    ['README hash', (m: Record<string, unknown>) => (m.readme_sha256 = ''), /README/],
    ['weak province share', (m: Record<string, unknown>) => (m.weak_province_coverage = {}), /weak_province_coverage/],
  ])('refuses a manifest with a bad %s', (_name, change, message) => {
    editManifest(change)
    expect(() => buildNewWards(release, null)).toThrow(message)
  })

  it.each([
    ['a renamed column', swap('carried_2022', 'population'), /columns/],
    ['a short ward_id', swap('99901001,2026', '9990101,2026'), /8 digits/],
    ['a repeated ward_id', swap('99901002,2026,2', '99901001,2026,1'), /repeats/],
    ['another boundary year', swap('99901001,2026', '99901001,2020'), /boundary_year/],
    ['a ward_number that is not the code', swap('99901001,2026,1', '99901001,2026,7'), /ward_number/],
    ['an unknown province', swap('WC,5200', 'ZZ,5200'), /province_code/],
    ['an empty municipality name', swap('Alpha (invented),WC,5200', ',WC,5200'), /municipality_name/],
    ['an unknown basis', swap('unchanged,false,4900', 'kept,false,4900'), /basis/],
    ['a flag not true or false', swap('unchanged,false,4900', 'unchanged,0,4900'), /very_uncertain/],
    ['half a range', swap('6100,5500,6800', '6100,5500,'), /empty together/],
    ['a range on an unchanged ward', swap('5200,,,unchanged', '5200,5000,5400,unchanged'), /only a split/],
    ['a range on a moved_whole ward', swap('7400,,,moved_whole', '7400,7000,7800,moved_whole'), /only a split/],
    ['a range on a figure of 0', swap('0,,,split', '0,0,1,split'), /only a split/],
    ['a split ward with no range', swap('6100,5500,6800', '6100,,'), /has no range/],
    ['a figure outside its range', swap('6100,5500,6800', '6100,6200,6800'), /outside its own range/],
    ['two model columns of three', swap('4900,3800,6400,', '4900,3800,,'), /empty together/],
    ['a note beside an estimate', swap('4900,3800,6400,', '4900,3800,6400,not_run'), /model_note/],
    ['no estimate and no note', swap(',,,,spans_folds', ',,,,'), /model_note/],
    ['an unknown note', swap(',,,,spans_folds', ',,,,later'), /model_note/],
    ['an estimate outside its interval', swap('4900,3800,6400', '4900,5000,6400'), /own interval/],
  ])('refuses %s in the ward file', (_name, change, message) => {
    editCsv(WARD_FILE, change)
    expect(() => buildNewWards(release, null)).toThrow(message)
  })

  it.each([
    ['a short 2020 code', swap(',99801001,', ',998010,'), /8 digits/],
    ['an unlisted 2026 ward', swap('99902003,99802003', '99909999,99802003'), /is not in/],
    ['a share above 1', swap('1.0000,5200', '1.2000,5200'), /share_of_old_ward/],
    ['a share with five decimals', swap('0.7625', '0.76251'), /share_of_old_ward/],
    ['a row of 0 people', swap('0.0002,1', '0.0000,0'), /0 people/],
    ['rows out of code order', swap('99901001,99801001', '99902003,99801001'), /code order/],
    ['a repeated pair', swap('99901003,99801003', '99901003,99801002'), /repeats/],
  ])('refuses %s in the sources file', (_name, change, message) => {
    editCsv(SOURCE_FILE, change)
    expect(() => buildNewWards(release, null)).toThrow(message)
  })
})

describe('prepareNewWards', () => {
  const run = (enabled: boolean) =>
    prepareNewWards({
      enabled,
      useFixture: true,
      sourceDir: path.join(work, 'none'),
      fixtureDir: release,
      destDir: path.join(work, 'public'),
    })

  it('writes the JSON and byte-for-byte copies of the CSV files', () => {
    run(true)
    expect(fs.readdirSync(path.join(work, 'public')).sort()).toEqual(
      ['new-wards.json', README_FILE, ...CSV_FILES].sort(),
    )
    for (const name of CSV_FILES) {
      expect(fs.readFileSync(path.join(work, 'public', name))).toEqual(
        fs.readFileSync(path.join(release, name)),
      )
    }
  })

  it('writes nothing with the flag off, and deletes what an earlier build left', () => {
    run(true)
    expect(run(false)).toBeNull()
    expect(fs.existsSync(path.join(work, 'public'))).toBe(false)
  })

  it('leaves no file behind when the release is refused', () => {
    run(true)
    fs.appendFileSync(path.join(release, WARD_FILE), 'x\n')
    expect(() => run(true)).toThrow(/SHA-256/)
    expect(fs.existsSync(path.join(work, 'public'))).toBe(false)
  })
})
