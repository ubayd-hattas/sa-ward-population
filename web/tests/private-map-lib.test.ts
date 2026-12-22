import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  PrivateMapError,
  assertDestination,
  checkResiduals,
  prepareDataset,
  publishToPrivateOut,
  // @ts-expect-error plain JavaScript module without type declarations
} from '../scripts/private-map-lib.mjs'

const FIXTURE = path.join(__dirname, '..', 'fixtures', 'private-synthetic')
const ON = { NEXT_PUBLIC_PRIVATE_MAP: '1' }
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

  it('copies the residuals into public-private only', () => {
    prepareDataset({ sourceDir: FIXTURE, destDir: dest(), webDir: web, env: ON })
    expect(fs.readdirSync(dest())).toEqual(['ward_residuals.json'])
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

  it('checks the residuals against the site ward index', () => {
    const wardsFile = path.join(web, 'public', 'data', 'wards.json')
    writeWardIndex(wardsFile, WARD_IDS)
    expect(() =>
      prepareDataset({ sourceDir: FIXTURE, destDir: dest(), webDir: web, env: ON, wardsFile }),
    ).not.toThrow()
    writeWardIndex(wardsFile, [...WARD_IDS, '99900099'])
    expect(() =>
      prepareDataset({ sourceDir: FIXTURE, destDir: dest(), webDir: web, env: ON, wardsFile }),
    ).toThrow(/residuals do not cover the wards/)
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

  it('says how to make the files when one is missing', () => {
    expect(() =>
      prepareDataset({ sourceDir: web, destDir: dest(), webDir: web, env: ON }),
    ).toThrow(/wardpop\.ingest\.outlines/)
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
    return staging
  }

  it('copies into out-private and never into out', () => {
    const staging = stage()
    fs.mkdirSync(path.join(web, 'out-private'))
    publishToPrivateOut({ stagingDir: staging, webDir: web, env: ON })
    const base = path.join(web, 'out-private', 'private-map')
    expect(fs.existsSync(path.join(base, 'ward_residuals.json'))).toBe(true)
    expect(fs.existsSync(path.join(web, 'out'))).toBe(false)
  })

  it('stops when the private build did not run', () => {
    const staging = stage()
    expect(() => publishToPrivateOut({ stagingDir: staging, webDir: web, env: ON })).toThrow(/did not run/)
  })

  it('stops when the residuals were not staged', () => {
    stage()
    fs.mkdirSync(path.join(web, 'out-private'))
    expect(() =>
      publishToPrivateOut({ stagingDir: path.join(web, 'empty'), webDir: web, env: ON }),
    ).toThrow(/prepare-private-map first/)
  })
})
