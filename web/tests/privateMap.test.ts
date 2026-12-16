import fs from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import {
  DIFFERENCE_CLASSES,
  MDB_CREDIT_PROVISIONAL,
  MapDataError,
  NO_DATA_COLOUR,
  RESIDUAL_CLASSES,
  boundsOf,
  buildScale,
  classIndex,
  colouredCollection,
  parseIndex,
  parseOutlines,
  parseResiduals,
  residualText,
  undrawn,
  unionBounds,
} from '../src/lib/privateMap'
import type { Ward } from '../src/lib/wards'

const FIXTURE = path.join(__dirname, '..', 'fixtures', 'private-synthetic')
const read = (name: string): unknown => JSON.parse(fs.readFileSync(path.join(FIXTURE, name), 'utf-8'))

const index = parseIndex(read('outlines/index.json'))
const collections = index.provinces.map((entry) => parseOutlines(read(`outlines/${entry.file}`)))
const residuals = parseResiduals(read('ward_residuals.json'))

function ward(id: string, differencePct: number | null): Ward {
  return {
    id,
    number: '1',
    municipalityCode: 'SYN1',
    municipalityName: 'Synthetic Municipality 1',
    district: 'DC1',
    province: 'WC',
    estimate: 1000,
    low: 500,
    high: 2000,
    reference: 900,
    differencePct,
  }
}

describe('parsing', () => {
  it('reads the synthetic index, nine province files and the residuals', () => {
    expect(index.provinces.map((p) => p.province)).toEqual([
      'WC', 'EC', 'NC', 'FS', 'KZN', 'NW', 'GT', 'MP', 'LIM',
    ])
    expect(collections.map((c) => c.features.length)).toEqual(index.provinces.map((p) => p.wards))
    expect(residuals.wards).toHaveLength(12)
  })

  it('refuses an index that is not on 2020 wards, has no provinces or has a bad entry', () => {
    expect(() => parseIndex({ ...(read('outlines/index.json') as object), boundary_year: 2016 })).toThrow(MapDataError)
    expect(() => parseIndex({ boundary_year: 2020, provinces: [] })).toThrow(/no provinces/)
    expect(() => parseIndex({ boundary_year: 2020, provinces: [{ province: 'WC' }] })).toThrow(/lacks/)
  })

  it('refuses outlines whose ward_id is a number, or another boundary year, or none', () => {
    const feature = (properties: object) => ({ type: 'Feature', properties, geometry: {} })
    const collection = (properties: object) => ({
      type: 'FeatureCollection',
      features: [feature(properties)],
    })
    expect(() => parseOutlines(collection({ ward_id: 1, boundary_year: 2020 }))).toThrow(MapDataError)
    expect(() => parseOutlines(collection({ ward_id: '1', boundary_year: 2016 }))).toThrow(MapDataError)
    expect(() => parseOutlines({ type: 'FeatureCollection', features: [] })).toThrow(/no wards/)
    expect(() => parseOutlines({ type: 'Topology' })).toThrow(MapDataError)
  })

  it('refuses a residuals file with a bad record or no wards', () => {
    const file = read('ward_residuals.json') as { wards: object[] }
    expect(() => parseResiduals({ ...file, wards: [{ ward_code: 1, boundary_year: 2020, log_error: 0 }] })).toThrow(
      MapDataError,
    )
    expect(() => parseResiduals({ ...file, wards: [] })).toThrow(/no wards/)
  })
})

describe('difference colours', () => {
  it('puts the class edges where the key says', () => {
    expect(classIndex(-0.3, DIFFERENCE_CLASSES)).toBe(0)
    expect(classIndex(-0.25, DIFFERENCE_CLASSES)).toBe(1)
    expect(classIndex(-0.1, DIFFERENCE_CLASSES)).toBe(2)
    expect(classIndex(0.09, DIFFERENCE_CLASSES)).toBe(2)
    expect(classIndex(0.1, DIFFERENCE_CLASSES)).toBe(3)
    expect(classIndex(0.25, DIFFERENCE_CLASSES)).toBe(4)
  })

  it('colours each ward by its difference, and greys one with no figure or no record', () => {
    const wards = new Map([
      ['a', ward('a', 0.3)],
      ['b', ward('b', -0.02)],
      ['c', ward('c', null)],
    ])
    const scale = buildScale('difference', wards, new Map())
    expect(scale.colourOf('a')).toBe(DIFFERENCE_CLASSES[4]?.colour)
    expect(scale.colourOf('b')).toBe(DIFFERENCE_CLASSES[2]?.colour)
    expect(scale.colourOf('c')).toBe(NO_DATA_COLOUR)
    expect(scale.colourOf('unknown')).toBe(NO_DATA_COLOUR)
  })

  it('merges every province into one collection with a fill on each feature', () => {
    const scale = buildScale('difference', new Map([['99900001', ward('99900001', 0.3)]]), new Map())
    const merged = colouredCollection(collections, scale)
    expect(merged.features).toHaveLength(12)
    expect(merged.features.every((f) => typeof f.properties.ward_id === 'string')).toBe(true)
    const first = merged.features.find((f) => f.properties.ward_id === '99900001')
    expect((first?.properties as { fill?: string }).fill).toBe(DIFFERENCE_CLASSES[4]?.colour)
    const rest = merged.features.filter((f) => f.properties.ward_id !== '99900001')
    expect(rest.every((f) => (f.properties as { fill?: string }).fill === NO_DATA_COLOUR)).toBe(true)
  })

  it('words every class as above or below, not as a fault', () => {
    const labels = [...DIFFERENCE_CLASSES, ...RESIDUAL_CLASSES].map((c) => c.label)
    for (const label of labels) expect(label).toMatch(/\b(above|below|within)\b/i)
    expect(labels.join(' ')).not.toMatch(/error|inaccura|fault/i)
  })
})

describe('residual colours', () => {
  it('puts the class edges at the 10% and 25% marks of the ratio to the Stats SA figure', () => {
    expect(classIndex(Math.log(0.7), RESIDUAL_CLASSES)).toBe(0)
    expect(classIndex(Math.log(0.8), RESIDUAL_CLASSES)).toBe(1)
    expect(classIndex(Math.log(0.95), RESIDUAL_CLASSES)).toBe(2)
    expect(classIndex(Math.log(1.2), RESIDUAL_CLASSES)).toBe(3)
    expect(classIndex(Math.log(1.3), RESIDUAL_CLASSES)).toBe(4)
  })

  it('uses the same colours and edges as the difference classes, as ratios', () => {
    expect(RESIDUAL_CLASSES.map((c) => c.colour)).toEqual(DIFFERENCE_CLASSES.map((c) => c.colour))
    const ratios = [0.75, 0.9, 1.1, 1.25]
    expect(RESIDUAL_CLASSES.slice(1).map((c) => Math.exp(c.from))).toEqual(
      ratios.map((r) => expect.closeTo(r, 10)),
    )
  })

  it('colours each ward by its log error and greys a ward with none', () => {
    const logErrors = new Map(residuals.wards.map((w) => [w.ward_code, w.log_error]))
    const scale = buildScale('residual', new Map(), logErrors)
    // The fixture gives ward 99900004 a log error of 0.3 and ward 99900005 one of -0.4.
    expect(scale.colourOf('99900004')).toBe(RESIDUAL_CLASSES[4]?.colour)
    expect(scale.colourOf('99900005')).toBe(RESIDUAL_CLASSES[0]?.colour)
    expect(scale.colourOf('00000000')).toBe(NO_DATA_COLOUR)
  })

  it('writes a log error as a ratio too', () => {
    expect(residualText(Math.log(1.1))).toBe('+10.0% (log error +0.095)')
    expect(residualText(Math.log(0.8))).toBe('-20.0% (log error -0.223)')
    expect(residualText(undefined)).toBe('not available')
  })
})

describe('ward counts', () => {
  it('counts listed wards that no loaded file draws', () => {
    const all = ['99900001', '99900002', '12345678'].map((id) => ward(id, 0))
    expect(undrawn(all, collections)).toBe(1)
    expect(undrawn(all, [])).toBe(3)
  })
})

describe('bounds', () => {
  it('covers an outline, and the union covers every province in the index', () => {
    const first = collections[0]?.features[0]
    expect(first).toBeDefined()
    const [west, south, east, north] = boundsOf(first!)
    expect(west).toBeCloseTo(19.0)
    expect(south).toBeCloseTo(-33.8)
    expect(east).toBeCloseTo(19.3)
    expect(north).toBeCloseTo(-33.5)
    const [uw, us, ue, un] = unionBounds(index.provinces.map((p) => p.bounds))
    expect(uw).toBeCloseTo(19.0)
    expect(us).toBeCloseTo(-33.8)
    expect(ue).toBeCloseTo(30.8)
    expect(un).toBeCloseTo(-23.2)
  })
})

describe('the credit', () => {
  it('is the plain provisional line, until MDB\'s own wording is filed (W12, L2)', () => {
    expect(MDB_CREDIT_PROVISIONAL).toBe('Ward boundaries: Municipal Demarcation Board')
    const source = fs.readFileSync(path.join(__dirname, '..', 'src', 'lib', 'privateMap.ts'), 'utf-8')
    expect(source).toMatch(/PROVISIONAL credit/)
  })
})

// The map must stay reachable only from the private route, so a normal build never bundles it.
describe('what can reach the map code', () => {
  function walk(dir: string): string[] {
    return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
      const full = path.join(dir, entry.name)
      return entry.isDirectory() ? walk(full) : [full]
    })
  }
  const SRC = path.join(__dirname, '..', 'src')
  const files = walk(SRC).filter((f) => /\.(ts|tsx)$/.test(f))
  const rel = (f: string) => path.relative(SRC, f).replaceAll('\\', '/')
  const text = (f: string) => fs.readFileSync(f, 'utf-8')

  it('imports maplibre-gl in the map component only', () => {
    const importers = files.filter((f) => /maplibre-gl/.test(text(f))).map(rel)
    expect(importers).toEqual(['components/PrivateMap.tsx'])
  })

  it('imports the map component from the private route only', () => {
    const importers = files
      .filter((f) => /components\/PrivateMap['"]|from ['"]\.\/PrivateMap['"]/.test(text(f)))
      .map(rel)
    expect(importers).toEqual(['app/map/page.private.tsx'])
  })

  it('keeps the only route under app/map a private page, so nothing else makes /map', () => {
    expect(walk(path.join(SRC, 'app', 'map')).map(rel)).toEqual(['app/map/page.private.tsx'])
  })

  it('links to /map from no page and no navigation', () => {
    const links = files.filter((f) => /['"`]\/map\/?['"`#]/.test(text(f))).map(rel)
    expect(links).toEqual([])
  })

  it('keeps the near-white class and the no-data grey off the map background colour', () => {
    const component = text(path.join(SRC, 'components', 'PrivateMap.tsx'))
    const background = /'background-color': '(#[0-9a-f]{6})'/i.exec(component)?.[1]
    expect(background).toBeDefined()
    const colours = [...DIFFERENCE_CLASSES.map((c) => c.colour), NO_DATA_COLOUR]
    expect(colours).not.toContain(background)
  })

  it('does not put an image role over the focusable map canvas, and adds zoom buttons', () => {
    const component = text(path.join(SRC, 'components', 'PrivateMap.tsx'))
    expect(component).not.toMatch(/role="img"/)
    expect(component).toMatch(/new NavigationControl\(/)
  })
})
