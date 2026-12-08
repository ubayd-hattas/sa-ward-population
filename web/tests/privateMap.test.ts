import fs from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import {
  DIFFERENCE_CLASSES,
  MapDataError,
  NO_DATA_COLOUR,
  buildScale,
  classIndex,
  collectionBounds,
  colouredCollection,
  densityClasses,
  differenceText,
  intervalText,
  join,
  matchesFilter,
  parseEstimates,
  parseOutlines,
  parseResiduals,
  residualText,
  RESIDUAL_CLASSES,
  signedPercent,
} from '../src/lib/privateMap'

const FIXTURE = path.join(__dirname, '..', 'fixtures', 'private-synthetic')
const read = (name: string): unknown => JSON.parse(fs.readFileSync(path.join(FIXTURE, name), 'utf-8'))

const estimates = parseEstimates(read('ward_estimates.json'))
const outlines = parseOutlines(read('wards_wc_simplified.geojson'))
const joined = join(outlines, estimates)

describe('parsing', () => {
  it('reads the synthetic files', () => {
    expect(estimates.wards).toHaveLength(6)
    expect(outlines.features).toHaveLength(6)
    expect(joined.unmatched).toBe(0)
  })

  it('refuses a ward that is not on 2020 boundaries', () => {
    const bad = JSON.parse(JSON.stringify(read('ward_estimates.json')))
    bad.wards[0].boundary_year = 2016
    expect(() => parseEstimates(bad)).toThrow(MapDataError)
  })

  it('refuses an empty ward list and an empty outline file', () => {
    expect(() => parseEstimates({ ...(read('ward_estimates.json') as object), wards: [] })).toThrow(MapDataError)
    expect(() => parseOutlines({ type: 'FeatureCollection', features: [] })).toThrow(MapDataError)
  })

  it('refuses outlines whose ward_id is a number', () => {
    const bad = JSON.parse(JSON.stringify(read('wards_wc_simplified.geojson')))
    bad.features[0].properties.ward_id = 10000001
    expect(() => parseOutlines(bad)).toThrow(MapDataError)
  })

  it('counts an outline with no ward record instead of dropping it', () => {
    const fewer = { ...estimates, wards: estimates.wards.slice(1) }
    expect(join(outlines, fewer).unmatched).toBe(1)
  })
})

describe('difference colours', () => {
  it('puts the class edges where the legend says', () => {
    const at = (value: number) => classIndex(value, DIFFERENCE_CLASSES)
    expect(at(-0.5)).toBe(0)
    expect(at(-0.25)).toBe(1)
    expect(at(-0.0999)).toBe(2)
    expect(at(0)).toBe(2)
    expect(at(0.1)).toBe(3)
    expect(at(0.25)).toBe(4)
  })

  it('colours each synthetic ward by its difference and greys the one with no figure', () => {
    const scale = buildScale('difference', joined)
    const colour = (code: string) => scale.colourOf(code, 4)
    expect(colour('10000001')).toBe(DIFFERENCE_CLASSES[3]?.colour) // +20%
    expect(colour('10000002')).toBe(DIFFERENCE_CLASSES[0]?.colour) // -27%
    expect(colour('10000003')).toBe(DIFFERENCE_CLASSES[2]?.colour) // -1%
    expect(colour('10000004')).toBe(DIFFERENCE_CLASSES[4]?.colour) // +50%
    expect(colour('10000005')).toBe(DIFFERENCE_CLASSES[1]?.colour) // -14%
    expect(colour('10000006')).toBe(NO_DATA_COLOUR) // Stats SA figure 0: no percentage
  })

  it('writes a fill into every feature', () => {
    const coloured = colouredCollection(joined, buildScale('difference', joined))
    expect(coloured.features.every((f) => typeof (f.properties as { fill?: string }).fill === 'string')).toBe(true)
  })

  it('words every class as above or below, not as a fault', () => {
    for (const item of DIFFERENCE_CLASSES) expect(item.label).toMatch(/above|below|Within/)
  })
})

describe('residual colours', () => {
  const residuals = parseResiduals(read('ward_residuals.json'))
  const withResiduals = join(outlines, estimates, residuals)

  it('reads the synthetic residuals and refuses a bad file', () => {
    expect(residuals.wards).toHaveLength(6)
    expect(withResiduals.residuals.get('10000001')).toBe(0.3)
    expect(joined.residuals.size).toBe(0)
    const bad = JSON.parse(JSON.stringify(read('ward_residuals.json')))
    bad.wards[0].log_error = 'high'
    expect(() => parseResiduals(bad)).toThrow(MapDataError)
    expect(() => parseResiduals({ ...bad, wards: [] })).toThrow(MapDataError)
  })

  it('puts the class edges at the 10% and 25% marks of the ratio to the Stats SA figure', () => {
    const at = (value: number) => classIndex(value, RESIDUAL_CLASSES)
    expect(at(-0.29)).toBe(0)
    expect(at(Math.log(0.75))).toBe(1)
    expect(at(Math.log(0.9))).toBe(2)
    expect(at(0)).toBe(2)
    expect(at(Math.log(1.1))).toBe(3)
    expect(at(Math.log(1.25))).toBe(4)
  })

  it('colours each synthetic ward by its log error and greys a ward with none', () => {
    const scale = buildScale('residual', withResiduals)
    const colour = (code: string) => scale.colourOf(code, 4)
    expect(colour('10000001')).toBe(RESIDUAL_CLASSES[4]?.colour)
    expect(colour('10000002')).toBe(RESIDUAL_CLASSES[0]?.colour)
    expect(colour('10000003')).toBe(RESIDUAL_CLASSES[2]?.colour)
    expect(colour('10000004')).toBe(RESIDUAL_CLASSES[3]?.colour)
    expect(colour('10000005')).toBe(RESIDUAL_CLASSES[1]?.colour)
    expect(buildScale('residual', joined).colourOf('10000001', 4)).toBe(NO_DATA_COLOUR)
  })

  it('words every class as above or below, and writes the log error as a ratio too', () => {
    for (const item of RESIDUAL_CLASSES) expect(item.label).toMatch(/above|below|Within/)
    expect(residualText(Math.log(1.2))).toBe('+20.0% (log error +0.182)')
    expect(residualText(undefined)).toBe('not available')
  })
})

describe('density colours', () => {
  it('makes five classes with ordered breaks', () => {
    const classes = densityClasses(Array.from({ length: 100 }, (_, i) => i * 10))
    expect(classes).toHaveLength(5)
    const edges = classes.map((c) => c.from)
    expect(edges.slice(1)).toEqual([...edges.slice(1)].sort((a, b) => a - b))
  })

  it('has no classes for no data', () => {
    expect(densityClasses([])).toEqual([])
  })

  it('colours the densest synthetic ward in the top class', () => {
    const scale = buildScale('density', joined)
    const top = scale.classes.at(-1)?.colour
    // Ward 10000006 has 1000 people in 9 km2; ward 10000001 has 12000 in 4 km2.
    expect(scale.colourOf('10000001', 4)).toBe(top)
  })
})

describe('text', () => {
  const ward = estimates.wards[0]!

  it('shows the estimate with its interval and a signed difference', () => {
    expect(intervalText(ward)).toMatch(/9.500 to 15.200/)
    expect(differenceText(ward)).toMatch(/^\+2.000 \(\+20\.0%\)$/)
  })

  it('says so when a percentage cannot be worked out', () => {
    expect(signedPercent(null)).toBe('not available')
  })

  it('filters by municipality, number and code, ignoring case', () => {
    expect(matchesFilter(ward, 'synthetic ALPHA')).toBe(true)
    expect(matchesFilter(ward, '10000001')).toBe(true)
    expect(matchesFilter(ward, 'beta')).toBe(false)
    expect(matchesFilter(ward, '')).toBe(true)
  })
})

describe('bounds', () => {
  it('covers every outline, including the multipolygon', () => {
    const [west, south, east, north] = collectionBounds(outlines)
    expect(west).toBeCloseTo(18.3)
    expect(south).toBeCloseTo(-34.2)
    expect(east).toBeGreaterThan(18.4)
    expect(north).toBeGreaterThan(-34.15)
  })
})
