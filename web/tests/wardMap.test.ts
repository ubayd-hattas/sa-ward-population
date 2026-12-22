import fs from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import {
  DIFFERENCE_CLASSES,
  MDB_CREDIT,
  MapDataError,
  NO_DATA_COLOUR,
  POPULATION_CLASSES,
  boundsOf,
  classIndex,
  colouredCollection,
  densityText,
  differenceScale,
  parseIndex,
  parseOutlines,
  populationScale,
  undrawn,
  unionBounds,
} from '../src/lib/wardMap'
import { RESIDUAL_CLASSES, parseResiduals, residualScale, residualText } from '../src/lib/residuals'
import type { Ward } from '../src/lib/wards'

const FIXTURES = path.join(__dirname, '..', 'fixtures')
const read = (name: string): unknown =>
  JSON.parse(fs.readFileSync(path.join(FIXTURES, name.startsWith('outlines/') ? 'map-synthetic' : 'private-synthetic', name), 'utf-8'))

const index = parseIndex(read('outlines/index.json'))
const collections = index.provinces.map((entry) => parseOutlines(read(`outlines/${entry.file}`)))
const outline = (id: string, area = 1) => ({ ward_id: id, boundary_year: 2020, area_km2: area })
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

  it('refuses outlines whose ward_id is a number, or another boundary year, or no area, or none', () => {
    const feature = (properties: object) => ({ type: 'Feature', properties, geometry: {} })
    const collection = (properties: object) => ({
      type: 'FeatureCollection',
      features: [feature(properties)],
    })
    expect(() => parseOutlines(collection({ ward_id: 1, boundary_year: 2020, area_km2: 1 }))).toThrow(MapDataError)
    expect(() => parseOutlines(collection({ ward_id: '1', boundary_year: 2016, area_km2: 1 }))).toThrow(MapDataError)
    expect(() => parseOutlines(collection({ ward_id: '1', boundary_year: 2020 }))).toThrow(/area_km2/)
    expect(() => parseOutlines(collection({ ward_id: '1', boundary_year: 2020, area_km2: 0 }))).toThrow(/area_km2/)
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

describe('population colours', () => {
  const at = (estimate: number, area: number) =>
    populationScale(new Map([['a', { ...ward('a', 0), estimate }]])).colourOf(outline('a', area))

  it('breaks at fixed powers of ten', () => {
    expect(POPULATION_CLASSES.slice(1).map((c) => c.from)).toEqual([1, 10, 100, 1000, 10000])
  })

  it('colours by people per km2, so two wards with the same estimate can differ', () => {
    expect(at(9000, 10000)).toBe(POPULATION_CLASSES[0]?.colour)
    expect(at(9000, 9)).toBe(POPULATION_CLASSES[4]?.colour)
    expect(at(9000, 0.5)).toBe(POPULATION_CLASSES[5]?.colour)
  })

  it('goes from light to dark in one direction', () => {
    const light = POPULATION_CLASSES.map((c) => {
      const n = parseInt(c.colour.slice(1), 16)
      return 0.2126 * (n >> 16) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255)
    })
    expect([...light].sort((a, b) => b - a)).toEqual(light)
  })

  it('greys an outline with no ward', () => {
    expect(populationScale(new Map()).colourOf(outline('x'))).toBe(NO_DATA_COLOUR)
  })

  it('gives the number behind the colour with its interval (W2)', () => {
    const spaces = (text: string) => text.replace(/\s/g, ' ')
    expect(spaces(densityText(ward('a', 0), 10))).toBe(
      'Model estimate of people per km²: 100 (90% interval: 50.0 to 200), over 10.0 km².',
    )
    expect(spaces(densityText(ward('a', 0), 2500))).toBe(
      'Model estimate of people per km²: 0.4 (90% interval: 0.2 to 0.8), over 2 500 km².',
    )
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
    const scale = differenceScale(wards)
    expect(scale.colourOf(outline('a'))).toBe(DIFFERENCE_CLASSES[4]?.colour)
    expect(scale.colourOf(outline('b'))).toBe(DIFFERENCE_CLASSES[2]?.colour)
    expect(scale.colourOf(outline('c'))).toBe(NO_DATA_COLOUR)
    expect(scale.colourOf(outline('unknown'))).toBe(NO_DATA_COLOUR)
  })

  it('merges every province into one collection with a fill on each feature', () => {
    const scale = differenceScale(new Map([['99900001', ward('99900001', 0.3)]]))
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
    const scale = residualScale(logErrors)
    // The fixture gives ward 99900004 a log error of 0.3 and ward 99900005 one of -0.4.
    expect(scale.colourOf(outline('99900004'))).toBe(RESIDUAL_CLASSES[4]?.colour)
    expect(scale.colourOf(outline('99900005'))).toBe(RESIDUAL_CLASSES[0]?.colour)
    expect(scale.colourOf(outline('00000000'))).toBe(NO_DATA_COLOUR)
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
  it('is the wording of decision W20', () => {
    expect(MDB_CREDIT).toBe(
      'Ward boundaries: Municipal Demarcation Board, 2020 delimitation. Simplified for display.',
    )
  })

  it('is drawn by the map component, with the portal link and the no-endorsement line', () => {
    const component = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'WardMap.tsx'), 'utf-8')
    expect(component).toContain('{MDB_CREDIT}')
    expect(component).toContain('href={MDB_PORTAL}')
    expect(component).toContain('MDB has not endorsed this project')
  })
})

// The log error view must stay reachable only from the private route, so a normal build never
// bundles it (decision P25).
describe('what can reach the map and the private view', () => {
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
    expect(importers).toEqual(['components/WardMap.tsx'])
  })

  it('imports the log error code from the private route only', () => {
    const importing = (pattern: RegExp) => files.filter((f) => pattern.test(text(f))).map(rel)
    expect(importing(/\/ResidualMap['"]/)).toEqual(['app/residual-map/page.private.tsx'])
    expect(importing(/lib\/residuals['"]|\.\/residuals['"]/)).toEqual(['components/ResidualMap.tsx'])
    expect(walk(path.join(SRC, 'app', 'residual-map')).map(rel)).toEqual(['app/residual-map/page.private.tsx'])
  })

  it('names the residuals file and the private route in no public file', () => {
    const own = ['components/ResidualMap.tsx', 'lib/residuals.ts', 'app/residual-map/page.private.tsx']
    const mentions = files.filter((f) => /ward_residuals|residual-map|private-map/.test(text(f))).map(rel)
    expect(mentions.filter((f) => !own.includes(f))).toEqual([])
  })

  it('offers no download of the outlines', () => {
    for (const f of files) expect(text(f), rel(f)).not.toMatch(/\bdownload=|\sdownload>|createObjectURL/)
  })

  it('keeps the near-white class and the no-data grey off the map background colour', () => {
    const component = text(path.join(SRC, 'components', 'WardMap.tsx'))
    const background = /'background-color': '(#[0-9a-f]{6})'/i.exec(component)?.[1]
    expect(background).toBeDefined()
    const colours = [...[...DIFFERENCE_CLASSES, ...POPULATION_CLASSES].map((c) => c.colour), NO_DATA_COLOUR]
    expect(colours).not.toContain(background)
  })

  it('does not put an image role over the focusable map canvas, and adds zoom buttons', () => {
    const component = text(path.join(SRC, 'components', 'WardMap.tsx'))
    expect(component).not.toMatch(/role="img"/)
    expect(component).toMatch(/new NavigationControl\(/)
  })
})
