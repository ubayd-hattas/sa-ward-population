import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  PrivateMapError,
  assertDestination,
  checkData,
  checkResiduals,
  prepareDataset,
  publishToPrivateOut,
  // @ts-expect-error plain JavaScript module without type declarations
} from '../scripts/private-map-lib.mjs'

const FIXTURE = path.join(__dirname, '..', 'fixtures', 'private-synthetic')
const ON = { NEXT_PUBLIC_PRIVATE_MAP: '1' }
const PROVINCES = ['WC', 'EC', 'NC', 'FS', 'KZN', 'NW', 'GT', 'MP', 'LIM']
const WARD_IDS = new Set(Array.from({ length: 12 }, (_, i) => `999000${String(i + 1).padStart(2, '0')}`))

let web: string

beforeEach(() => {
  web = fs.mkdtempSync(path.join(os.tmpdir(), 'private-map-'))
})

afterEach(() => {
  fs.rmSync(web, { recursive: true, force: true })
})

function readFixture(name: string): any {
  return JSON.parse(fs.readFileSync(path.join(FIXTURE, name), 'utf-8'))
}

function fixtureCollections(): Record<string, any> {
  return Object.fromEntries(
    PROVINCES.map((code) => [code, readFixture(path.join('outlines', `${code}.geojson`))]),
  )
}

/** The site's ward index as prepare-data writes it, holding only the ward ids that matter here. */
function writeWardIndex(file: string, ids: Iterable<string>): void {
  fs.mkdirSync(path.dirname(file), { recursive: true })
  fs.writeFileSync(file, JSON.stringify({ rows: [...ids].map((id) => [id]) }))
}

describe('the flag', () => {
  it.each([{}, { NEXT_PUBLIC_PRIVATE_MAP: '0' }, { NEXT_PUBLIC_PRIVATE_MAP: 'true' }])(
    'stops prepareDataset unless it is exactly "1" (%j)',
    (env) => {
      expect(() =>
        prepareDataset({
          sourceDir: FIXTURE,
          destDir: path.join(web, 'public-private'),
          webDir: web,
          env,
        }),
      ).toThrow(PrivateMapError)
      expect(fs.existsSync(path.join(web, 'public-private'))).toBe(false)
    },
  )

  it('stops publishToPrivateOut unless it is "1"', () => {
    expect(() =>
      publishToPrivateOut({ stagingDir: path.join(web, 'public-private'), webDir: web, env: {} }),
    ).toThrow(PrivateMapError)
  })
})

describe('destinations', () => {
  it.each(['public', 'public/data', 'out', 'out/map', 'somewhere-else'])(
    'refuses %s',
    (folder) => {
      expect(() => assertDestination(path.join(web, folder), web, 'public-private')).toThrow(
        PrivateMapError,
      )
    },
  )

  it('refuses a path that climbs out of public-private into public', () => {
    const sneaky = path.join(web, 'public-private', '..', 'public')
    expect(() => assertDestination(sneaky, web, 'public-private')).toThrow(PrivateMapError)
  })

  it('refuses to stage into web/public or web/out', () => {
    for (const folder of ['public', 'out']) {
      expect(() =>
        prepareDataset({ sourceDir: FIXTURE, destDir: path.join(web, folder), webDir: web, env: ON }),
      ).toThrow(/public build|only web/)
      expect(fs.existsSync(path.join(web, folder))).toBe(false)
    }
  })

  function tryLink(target: string, link: string): boolean {
    try {
      fs.symlinkSync(target, link, 'junction') // a junction on Windows; the type is ignored elsewhere
      return true
    } catch (error) {
      console.warn(`SKIPPED: this OS refused to create a link (${(error as Error).message})`)
      return false
    }
  }

  it('refuses a public-private that is a link to web/public', () => {
    fs.mkdirSync(path.join(web, 'public'))
    if (!tryLink(path.join(web, 'public'), path.join(web, 'public-private'))) return
    expect(() => assertDestination(path.join(web, 'public-private'), web, 'public-private')).toThrow(
      /symlink or junction/,
    )
    expect(() =>
      prepareDataset({
        sourceDir: FIXTURE,
        destDir: path.join(web, 'public-private'),
        webDir: web,
        env: ON,
      }),
    ).toThrow(PrivateMapError)
    expect(fs.readdirSync(path.join(web, 'public'))).toEqual([])
  })

  it('refuses a folder below public-private that is a link to web/out', () => {
    fs.mkdirSync(path.join(web, 'out'))
    fs.mkdirSync(path.join(web, 'public-private'))
    if (!tryLink(path.join(web, 'out'), path.join(web, 'public-private', 'sub'))) return
    expect(() =>
      assertDestination(path.join(web, 'public-private', 'sub', 'x'), web, 'public-private'),
    ).toThrow(/symlink or junction/)
  })

  it('refuses a destination outside web/', () => {
    expect(() => assertDestination(path.join(web, '..', 'elsewhere'), web, 'public-private')).toThrow(
      PrivateMapError,
    )
  })

  it('accepts public-private', () => {
    expect(() => assertDestination(path.join(web, 'public-private'), web, 'public-private')).not.toThrow()
  })
})

describe('prepareDataset', () => {
  const dest = () => path.join(web, 'public-private')

  it('copies the nine province files, their index and the residuals into public-private only', () => {
    prepareDataset({ sourceDir: FIXTURE, destDir: dest(), webDir: web, env: ON })
    expect(fs.readdirSync(dest()).sort()).toEqual(['outlines', 'ward_residuals.json'])
    expect(fs.readdirSync(path.join(dest(), 'outlines')).sort()).toEqual(
      [...PROVINCES.map((p) => `${p}.geojson`), 'index.json'].sort(),
    )
    expect(fs.existsSync(path.join(web, 'public'))).toBe(false)
    expect(fs.existsSync(path.join(web, 'out'))).toBe(false)
  })

  it('refuses to stage into web/public or web/out', () => {
    for (const folder of ['public', 'out']) {
      expect(() =>
        prepareDataset({ sourceDir: FIXTURE, destDir: path.join(web, folder), webDir: web, env: ON }),
      ).toThrow(/public build|only web/)
      expect(fs.existsSync(path.join(web, folder))).toBe(false)
    }
  })

  it('works without the residual layer, which is optional', () => {
    const source = path.join(web, 'source')
    fs.cpSync(FIXTURE, source, { recursive: true })
    fs.rmSync(path.join(source, 'ward_residuals.json'))
    prepareDataset({ sourceDir: source, destDir: dest(), webDir: web, env: ON })
    expect(fs.readdirSync(dest())).toEqual(['outlines'])
  })

  it('checks the outlines and residuals against the site ward index when it exists', () => {
    const wardsFile = path.join(web, 'public', 'data', 'wards.json')
    writeWardIndex(wardsFile, WARD_IDS)
    expect(() =>
      prepareDataset({ sourceDir: FIXTURE, destDir: dest(), webDir: web, env: ON, wardsFile }),
    ).not.toThrow()
    writeWardIndex(wardsFile, [...WARD_IDS, '99900099'])
    expect(() =>
      prepareDataset({ sourceDir: FIXTURE, destDir: dest(), webDir: web, env: ON, wardsFile }),
    ).toThrow(/do not match the site's ward index: 1 wards have no outline/)
  })

  it('refuses a residual layer that leaves a ward out', () => {
    const source = path.join(web, 'source')
    fs.cpSync(FIXTURE, source, { recursive: true })
    const residuals = readFixture('ward_residuals.json')
    residuals.wards.pop()
    fs.writeFileSync(path.join(source, 'ward_residuals.json'), JSON.stringify(residuals))
    const wardsFile = path.join(web, 'public', 'data', 'wards.json')
    writeWardIndex(wardsFile, WARD_IDS)
    expect(() =>
      prepareDataset({ sourceDir: source, destDir: dest(), webDir: web, env: ON, wardsFile }),
    ).toThrow(/residuals do not cover the wards/)
  })

  it('refuses an index that names a file outside the outlines folder', () => {
    const source = path.join(web, 'source')
    fs.cpSync(FIXTURE, source, { recursive: true })
    const index = readFixture(path.join('outlines', 'index.json'))
    index.provinces[0].file = '../ward_residuals.json'
    fs.writeFileSync(path.join(source, 'outlines', 'index.json'), JSON.stringify(index))
    expect(() =>
      prepareDataset({ sourceDir: source, destDir: dest(), webDir: web, env: ON }),
    ).toThrow(/not a plain file name/)
  })

  it('says how to make the files when one is missing', () => {
    expect(() =>
      prepareDataset({ sourceDir: web, destDir: dest(), webDir: web, env: ON }),
    ).toThrow(/wardpop\.ingest\.outlines/)
  })

  it('names a missing folder', () => {
    expect(() =>
      prepareDataset({
        sourceDir: path.join(web, 'nope'),
        destDir: dest(),
        webDir: web,
        env: ON,
      }),
    ).toThrow(/No data folder/)
  })
})

describe('checkData', () => {
  const index = () => readFixture(path.join('outlines', 'index.json'))

  it('passes the synthetic fixture, with and without the ward ids', () => {
    expect(checkData(index(), fixtureCollections(), undefined)).toEqual([])
    expect(checkData(index(), fixtureCollections(), WARD_IDS)).toEqual([])
  })

  it('refuses an index that does not list the nine provinces in order', () => {
    const broken = index()
    broken.provinces.pop()
    expect(checkData(broken, fixtureCollections(), undefined).join()).toMatch(/nine provinces/)
    const swapped = index()
    swapped.provinces.reverse()
    expect(checkData(swapped, fixtureCollections(), undefined).join()).toMatch(/nine provinces/)
  })

  it('refuses a ward in two province files', () => {
    const collections = fixtureCollections()
    collections.EC.features.push(collections.WC.features[0])
    expect(checkData(index(), collections, undefined).join()).toMatch(/also in WC|the index says/)
  })

  it('refuses a ward count that disagrees with the index', () => {
    const broken = index()
    broken.provinces[0].wards = 5
    expect(checkData(broken, fixtureCollections(), undefined).join()).toMatch(/the index says 5/)
  })

  it('refuses ward ids the site does not list, and wards with no outline', () => {
    const collections = fixtureCollections()
    collections.EC.features[0].properties.ward_id = '99999999'
    expect(checkData(index(), collections, WARD_IDS).join()).toMatch(
      /1 wards have no outline.*1 outlines are not wards/,
    )
  })

  it('refuses a number where the ward id should be text, and another boundary year', () => {
    const numbered = fixtureCollections()
    numbered.WC.features[0].properties.ward_id = 99900001
    expect(checkData(index(), numbered, undefined).join()).toMatch(/string ward_id/)
    const older = fixtureCollections()
    older.WC.features[0].properties.boundary_year = 2016
    expect(checkData(index(), older, undefined).join()).toMatch(/2020/)
  })

  it('refuses a missing or empty province file', () => {
    const collections = fixtureCollections()
    delete collections.GT
    expect(checkData(index(), collections, undefined).join()).toMatch(/GT: the outline file is not/)
    const empty = fixtureCollections()
    empty.GT = { type: 'FeatureCollection', features: [] }
    expect(checkData(index(), empty, undefined)).not.toEqual([])
  })
})

describe('checkResiduals', () => {
  it('passes the synthetic fixture and refuses a bad one', () => {
    expect(checkResiduals(readFixture('ward_residuals.json'), WARD_IDS)).toEqual([])
    const nan = readFixture('ward_residuals.json')
    nan.wards[0].log_error = null
    expect(checkResiduals(nan, WARD_IDS).join()).toMatch(/log_error/)
    const twice = readFixture('ward_residuals.json')
    twice.wards.push(twice.wards[0])
    expect(checkResiduals(twice, WARD_IDS).join()).toMatch(/twice/)
    expect(checkResiduals({ wards: [] }, WARD_IDS)).not.toEqual([])
  })
})

describe('publishToPrivateOut', () => {
  function stage(): string {
    const staging = path.join(web, 'public-private')
    prepareDataset({ sourceDir: FIXTURE, destDir: staging, webDir: web, env: ON })
    const worker = path.join(web, 'node_modules', 'maplibre-gl', 'dist')
    fs.mkdirSync(worker, { recursive: true })
    fs.writeFileSync(path.join(worker, 'maplibre-gl-worker.mjs'), '// worker')
    return staging
  }

  it('copies into out-private and never into out', () => {
    const staging = stage()
    fs.mkdirSync(path.join(web, 'out-private'))
    publishToPrivateOut({ stagingDir: staging, webDir: web, env: ON })
    const base = path.join(web, 'out-private', 'private-map')
    expect(fs.existsSync(path.join(base, 'outlines', 'WC.geojson'))).toBe(true)
    expect(fs.existsSync(path.join(base, 'outlines', 'index.json'))).toBe(true)
    expect(fs.existsSync(path.join(base, 'ward_residuals.json'))).toBe(true)
    expect(fs.existsSync(path.join(web, 'out-private', 'map-worker', 'maplibre-gl-worker.mjs'))).toBe(true)
    expect(fs.existsSync(path.join(web, 'out'))).toBe(false)
  })

  it('stops when the private build did not run', () => {
    const staging = stage()
    expect(() => publishToPrivateOut({ stagingDir: staging, webDir: web, env: ON })).toThrow(/did not run/)
  })

  it('stops when the outlines were not staged', () => {
    stage()
    fs.mkdirSync(path.join(web, 'out-private'))
    expect(() =>
      publishToPrivateOut({ stagingDir: path.join(web, 'empty'), webDir: web, env: ON }),
    ).toThrow(/prepare-private-map first/)
  })
})
