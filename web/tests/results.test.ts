import fs from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import { factorRange, percent, signed } from '../src/lib/format'
import {
  DataError,
  checkPilotNotice,
  parseManifest,
  parseResults,
  readW4Sentence,
} from '../src/lib/results'
import { compareWithBest, summariseCoverage } from '../src/lib/summary'

const fixture: unknown = JSON.parse(
  fs.readFileSync(
    path.join(__dirname, '..', 'fixtures', 'pilot-synthetic', 'results.json'),
    'utf-8',
  ),
)

function copy(): Record<string, unknown> {
  return structuredClone(fixture) as Record<string, unknown>
}

describe('parseResults', () => {
  it('reads the synthetic fixture', () => {
    const results = parseResults(fixture)
    expect(results.model_version).toBe('synthetic-fixture')
    expect(results.coverage_by_district.length).toBe(7)
    expect(results.coverage_target).toEqual([0.88, 0.92])
  })

  it('names the missing field when a table is not a list', () => {
    const bad = copy()
    bad.baselines = 'none'
    expect(() => parseResults(bad)).toThrow(/baselines/)
  })

  it('names the field when a number is missing', () => {
    const bad = copy()
    bad.baselines = [{ method: 'B0' }]
    expect(() => parseResults(bad)).toThrow(DataError)
  })

  it('refuses a file that does not say 2022', () => {
    const bad = copy()
    bad.estimate_year = 2023
    expect(() => parseResults(bad)).toThrow(/2022/)
  })

  it('reads the municipal summary', () => {
    const results = parseResults(fixture)
    expect(results.municipal_summary.municipalities).toBe(21)
  })

  it('refuses any per-district municipal list (W11: whole province only)', () => {
    const bad = copy()
    bad.municipal_coverage_by_district = [{ district_code: 'BB1', municipalities: 4, inside: 4 }]
    expect(() => parseResults(bad)).toThrow(/municipal_coverage_by_district/)
  })

  it.each(['coverage_by_municipality', 'municipal_by_district', 'anything_else'])(
    'refuses an extra top-level key, %s',
    (key) => {
      const bad = copy()
      bad[key] = []
      expect(() => parseResults(bad)).toThrow(new RegExp(`unexpected top-level keys: ${key}`))
    },
  )

  it.each([
    ['a negative count', { below: -1, inside: 20 }],
    ['a fractional count', { inside: 17.5, below: 1.5 }],
    ['counts that do not add up', { inside: 17 }],
  ])('refuses a municipal summary with %s', (_label, change) => {
    const bad = copy()
    bad.municipal_summary = { ...(bad.municipal_summary as object), ...change }
    expect(() => parseResults(bad)).toThrow(/municipal_summary/)
  })

  it('refuses a code or name inside the municipal summary', () => {
    const bad = copy()
    bad.municipal_summary = { ...(bad.municipal_summary as object), district_code: 'CPT' }
    expect(() => parseResults(bad)).toThrow(/unexpected keys: district_code/)
  })

  it('refuses a file with no municipal summary', () => {
    const bad = copy()
    delete bad.municipal_summary
    expect(() => parseResults(bad)).toThrow(/municipal_summary/)
  })

  it('refuses a municipal summary with a missing count', () => {
    const bad = copy()
    bad.municipal_summary = { ...(bad.municipal_summary as object), inside: '18' }
    expect(() => parseResults(bad)).toThrow(/municipal_summary\.inside/)
  })
  it('refuses an empty pilot notice', () => {
    const bad = copy()
    bad.pilot_notice = ''
    expect(() => parseResults(bad)).toThrow(/pilot_notice/)
  })
})

describe('parseManifest', () => {
  it('reads a manifest with a written date', () => {
    expect(parseManifest({ model_version: 'v', written: '2026-11-21' }).written).toBe('2026-11-21')
  })

  it.each(['', '   '])('refuses an empty written string (%j)', (written) => {
    expect(() => parseManifest({ model_version: 'v', written })).toThrow(DataError)
  })

  it('refuses a manifest with no written field', () => {
    expect(() => parseManifest({ model_version: 'v' })).toThrow(DataError)
  })
})

describe('the W4 sentence', () => {
  const decisions = fs.readFileSync(
    path.join(__dirname, '..', '..', 'docs', 'decisions.md'),
    'utf-8',
  )
  const w4 = readW4Sentence(decisions)

  it('is read from docs/decisions.md', () => {
    expect(w4).toMatch(/^Pilot: Western Cape only, 406 wards in 6 districts\./)
    expect(w4.endsWith('added.')).toBe(true)
  })

  it('matches the sentence in the synthetic fixture', () => {
    const notice = (fixture as { pilot_notice: string }).pilot_notice
    expect(() => checkPilotNotice(notice, w4)).not.toThrow()
  })

  it('throws on any difference, even one character', () => {
    for (const changed of [
      w4.replace('406', '407'),
      w4 + ' ',
      w4.replace('will change', 'may change'),
      w4.replace('.', ''),
    ]) {
      expect(() => checkPilotNotice(changed, w4)).toThrow(DataError)
    }
  })

  it('throws when decisions.md has no W4 row', () => {
    expect(() => readW4Sentence('| W3 | nothing |')).toThrow(DataError)
  })
})

describe('summaries', () => {
  const results = parseResults(fixture)

  it('compares the model with the best baseline for each metric', () => {
    const ward = compareWithBest(results, 'median_abs_pct_error')
    expect(ward?.best.method).toBe('B1')
    expect(ward?.modelLower).toBe(true)
    const rmse = compareWithBest(results, 'rmse_log_density')
    expect(rmse?.best.method).toBe('B1')
    expect(rmse?.modelLower).toBe(false)
  })

  it('finds the overall row and whether it is inside the target', () => {
    const coverage = summariseCoverage(results)
    expect(coverage.overall?.wards).toBe(400)
    expect(coverage.insideTarget).toBe(false)
    expect(coverage.smallest?.district_code).toBe('BB5')
  })
})

describe('format', () => {
  it('formats fractions, signs and factor ranges', () => {
    expect(percent(0.32)).toBe('32.0%')
    expect(signed(-0.1347)).toBe('-0.135')
    expect(signed(0.027)).toBe('+0.027')
    expect(factorRange(0.6523694)).toBe('0.52 to 1.92')
    expect(factorRange(null)).toBe('not applicable')
  })
})
