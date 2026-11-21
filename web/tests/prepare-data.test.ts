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

  it('refuses a results file that holds a ward list or geometry', () => {
    for (const bad of [
      { wards: [{ ward_code: '19100001' }] },
      { shape: { geometry: {} } },
      { shape: { coordinates: [1, 2] } },
    ]) {
      const source = path.join(work, `release-${Object.keys(bad)[0]}-${Math.random()}`)
      writeRelease(source, bad)
      expect(() =>
        prepareData({
          sourceDir: source,
          fixtureDir: FIXTURE_DIR,
          destDir: path.join(work, 'dest'),
          useFixture: false,
        }),
      ).toThrow(PrepareDataError)
    }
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
