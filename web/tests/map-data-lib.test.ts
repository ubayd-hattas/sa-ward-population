import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript module without type declarations
import { OUTLINE_PATHS, checkOutlines, prepareMap } from '../scripts/map-data-lib.mjs'

const FIXTURE = path.join(__dirname, '..', 'fixtures', 'map-synthetic')
const CODES = ['WC', 'EC', 'NC', 'FS', 'KZN', 'NW', 'GT', 'MP', 'LIM']
let work: string

beforeEach(() => {
  work = fs.mkdtempSync(path.join(os.tmpdir(), 'map-data-'))
  fs.cpSync(FIXTURE, path.join(work, 'public-map'), { recursive: true })
  fs.writeFileSync(path.join(work, 'worker.mjs'), '// worker')
  fs.writeFileSync(path.join(work, 'wards.json'), JSON.stringify({ rows: [...provinceOf()].map(([id, code]) => [id, '1', 'SYN', 'DC1', code]) }))
})
afterEach(() => fs.rmSync(work, { recursive: true, force: true }))

const read = (name: string) => JSON.parse(fs.readFileSync(path.join(FIXTURE, 'outlines', name), 'utf-8'))
const bytes = (code: string) => fs.statSync(path.join(FIXTURE, 'outlines', `${code}.geojson`)).size
const collections = () => Object.fromEntries(CODES.map((code) => [code, { data: read(`${code}.geojson`), bytes: bytes(code) }]))
const provinceOf = () =>
  new Map<string, string>(
    CODES.flatMap((code) => read(`${code}.geojson`).features.map((f: any): [string, string] => [f.properties.ward_id, code])),
  )
const run = (over: Record<string, string> = {}) =>
  prepareMap({
    sourceDir: path.join(work, 'public-map'),
    publicDir: path.join(work, 'public'),
    wardsFile: path.join(work, 'wards.json'),
    workerSource: path.join(work, 'worker.mjs'),
    ...over,
  })

describe('prepareMap', () => {
  it('copies the nine outline files, their index and the worker, and clears stale ones', () => {
    fs.mkdirSync(path.join(work, 'public', 'outlines'), { recursive: true })
    fs.writeFileSync(path.join(work, 'public', 'outlines', 'OLD.geojson'), '{}')
    run()
    expect(fs.readdirSync(path.join(work, 'public', 'outlines')).sort()).toEqual(
      [...OUTLINE_PATHS.map((p: string) => path.basename(p)), 'index.json'].sort(),
    )
    expect(fs.readdirSync(path.join(work, 'public', 'map-worker'))).toEqual(['maplibre-gl-worker.mjs'])
  })

  it.each(['private-map', 'Private', 'release-private'])('refuses to read from a folder called %s', (name) => {
    fs.cpSync(FIXTURE, path.join(work, name), { recursive: true })
    expect(() => run({ sourceDir: path.join(work, name) })).toThrow(/private folder/)
    expect(fs.existsSync(path.join(work, 'public'))).toBe(false)
  })

  it('names the command when the folder is missing', () => {
    expect(() => run({ sourceDir: path.join(work, 'nowhere') })).toThrow(/wardpop\.ingest\.outlines/)
  })

  it('writes nothing when the worker is missing or a file is faulty', () => {
    expect(() => run({ workerSource: path.join(work, 'none.mjs') })).toThrow(/npm ci/)
    fs.rmSync(path.join(work, 'public-map', 'outlines', 'GT.geojson'))
    expect(() => run()).toThrow(/should hold exactly/)
    expect(fs.existsSync(path.join(work, 'public'))).toBe(false)
  })
})

describe('checkOutlines on the index', () => {
  const faults = (edit: (index: any) => void) => {
    const index = read('index.json')
    edit(index)
    return checkOutlines(index, collections(), provinceOf()).join('\n')
  }

  it('accepts the fixture', () => expect(faults(() => {})).toBe(''))

  it.each<[string, (index: any) => void, RegExp]>([
    ['provinces in another order', (i) => i.provinces.reverse(), /nine provinces in order/],
    ['a missing province', (i) => i.provinces.pop(), /nine provinces in order/],
    ['an entry naming another file', (i) => (i.provinces[0].file = '../ward_residuals.json'), /bad file name/],
    ['bad bounds', (i) => (i.provinces[0].bounds = [1, 2]), /bad file name or bounds/],
    ['an extra key in an entry', (i) => (i.provinces[0].errors = 1), /extra key: errors/],
    ['an extra key', (i) => (i.private_notice = 'x'), /extra key: private_notice/],
    ['another title', (i) => (i.title = 'Private'), /unknown title/],
    ['a finer tolerance', (i) => (i.tolerance_m = 10), /below 250 m/],
    ['a ward count that does not match', (i) => (i.provinces[0].wards = 99), /the index says 99/],
    ['another boundary year', (i) => (i.boundary_year = 2016), /not on 2020/],
  ])('refuses %s', (_name, edit, why) => expect(faults(edit)).toMatch(why))
})
