import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  PrivateMapError,
  assertDestination,
  checkData,
  prepareDataset,
  publishToPrivateOut,
  // @ts-expect-error plain JavaScript module without type declarations
} from '../scripts/private-map-lib.mjs'

const FIXTURE = path.join(__dirname, '..', 'fixtures', 'private-synthetic')
const ON = { NEXT_PUBLIC_PRIVATE_MAP: '1' }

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
  it('copies the three files into public-private only', () => {
    const dest = path.join(web, 'public-private')
    prepareDataset({ sourceDir: FIXTURE, destDir: dest, webDir: web, env: ON })
    expect(fs.readdirSync(dest).sort()).toEqual([
      'ward_estimates.json',
      'ward_residuals.json',
      'wards_wc_simplified.geojson',
    ])
    expect(fs.existsSync(path.join(web, 'public'))).toBe(false)
    expect(fs.existsSync(path.join(web, 'out'))).toBe(false)
  })

  it('works without the residual layer, which is optional', () => {
    const release = path.join(web, 'release')
    fs.mkdirSync(path.join(release, 'private'), { recursive: true })
    for (const name of ['ward_estimates.json', 'wards_wc_simplified.geojson']) {
      fs.copyFileSync(path.join(FIXTURE, name), path.join(release, 'private', name))
    }
    const dest = path.join(web, 'public-private')
    prepareDataset({ sourceDir: release, destDir: dest, webDir: web, env: ON })
    expect(fs.readdirSync(dest).sort()).toEqual(['ward_estimates.json', 'wards_wc_simplified.geojson'])
  })

  it('refuses a residual layer whose wards do not match the ward records', () => {
    const release = path.join(web, 'release')
    fs.mkdirSync(path.join(release, 'private'), { recursive: true })
    for (const name of ['ward_estimates.json', 'wards_wc_simplified.geojson']) {
      fs.copyFileSync(path.join(FIXTURE, name), path.join(release, 'private', name))
    }
    const residuals = readFixture('ward_residuals.json')
    residuals.wards.pop()
    fs.writeFileSync(path.join(release, 'private', 'ward_residuals.json'), JSON.stringify(residuals))
    expect(() =>
      prepareDataset({
        sourceDir: release,
        destDir: path.join(web, 'public-private'),
        webDir: web,
        env: ON,
      }),
    ).toThrow(/residuals do not match/)
  })

  it('reads a release folder that keeps the files in private/', () => {
    const release = path.join(web, 'release')
    fs.mkdirSync(path.join(release, 'private'), { recursive: true })
    for (const name of ['ward_estimates.json', 'wards_wc_simplified.geojson']) {
      fs.copyFileSync(path.join(FIXTURE, name), path.join(release, 'private', name))
    }
    const dest = path.join(web, 'public-private')
    prepareDataset({ sourceDir: release, destDir: dest, webDir: web, env: ON })
    expect(fs.readdirSync(dest)).toHaveLength(2)
  })

  it('says how to make the files when one is missing', () => {
    expect(() =>
      prepareDataset({
        sourceDir: web,
        destDir: path.join(web, 'public-private'),
        webDir: web,
        env: ON,
      }),
    ).toThrow(/--with-private-map/)
  })

  it('names a missing folder', () => {
    expect(() =>
      prepareDataset({
        sourceDir: path.join(web, 'nope'),
        destDir: path.join(web, 'public-private'),
        webDir: web,
        env: ON,
      }),
    ).toThrow(/No data folder/)
  })
})

describe('checkData', () => {
  it('passes the synthetic fixture', () => {
    expect(checkData(readFixture('wards_wc_simplified.geojson'), readFixture('ward_estimates.json'))).toEqual([])
  })

  it('refuses ward ids that do not match', () => {
    const collection = readFixture('wards_wc_simplified.geojson')
    collection.features[0].properties.ward_id = '99999999'
    expect(checkData(collection, readFixture('ward_estimates.json')).join()).toMatch(/do not match/)
  })

  it('refuses a number where the ward id should be text', () => {
    const collection = readFixture('wards_wc_simplified.geojson')
    collection.features[0].properties.ward_id = 10000001
    expect(checkData(collection, readFixture('ward_estimates.json')).join()).toMatch(/string ward_id/)
  })

  it('refuses another boundary year', () => {
    const estimates = readFixture('ward_estimates.json')
    estimates.wards[0].boundary_year = 2016
    expect(checkData(readFixture('wards_wc_simplified.geojson'), estimates).join()).toMatch(/2020/)
  })

  it('refuses empty files', () => {
    expect(checkData({ type: 'FeatureCollection', features: [] }, { wards: [] })).not.toEqual([])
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
    expect(fs.existsSync(path.join(web, 'out-private', 'private-map', 'wards_wc_simplified.geojson'))).toBe(true)
    expect(fs.existsSync(path.join(web, 'out-private', 'private-map', 'ward_residuals.json'))).toBe(true)
    expect(fs.existsSync(path.join(web, 'out-private', 'map-worker', 'maplibre-gl-worker.mjs'))).toBe(true)
    expect(fs.existsSync(path.join(web, 'out'))).toBe(false)
  })

  it('stops when the private build did not run', () => {
    const staging = stage()
    expect(() => publishToPrivateOut({ stagingDir: staging, webDir: web, env: ON })).toThrow(/did not run/)
  })
})
