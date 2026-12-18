import { describe, expect, it } from 'vitest'
import { filterMunicipalities, sortMunicipalities, type MunicipalityRow } from '../src/lib/municipalities'
import { MAX_LISTED, differenceSentence, searchWards, toWards, type Ward } from '../src/lib/wards'

function ward(id: string, over: Partial<Ward> = {}): Ward {
  return {
    id,
    number: '1',
    municipalityCode: 'AAA',
    municipalityName: 'Alpha Local Municipality',
    district: 'DC1',
    province: 'WC',
    estimate: 1000,
    low: 500,
    high: 2000,
    reference: 1100,
    differencePct: -0.0909,
    ...over,
  }
}

describe('toWards', () => {
  it('maps a compact row to a ward with its municipality name', () => {
    const [w] = toWards({
      release_version: 'x',
      municipalities: { AAA: 'Alpha' },
      rows: [['11111111', '3', 'AAA', 'DC1', 'WC', 10, 5, 20, 11, null]],
    })
    expect(w).toMatchObject({ id: '11111111', municipalityName: 'Alpha', differencePct: null })
  })
})

describe('searchWards', () => {
  const wards = [
    ward('10101001'),
    ward('10101002'),
    ward('20201001', { municipalityCode: 'BBB', municipalityName: 'Beta Metropolitan', province: 'GT', district: 'DC9' }),
  ]

  it('lists nothing before the person searches', () => {
    expect(searchWards(wards, '', '')).toEqual({ listed: [], total: 0 })
    expect(searchWards(wards, '   ', '')).toEqual({ listed: [], total: 0 })
  })

  it('finds by ward code, whole or leading digits', () => {
    expect(searchWards(wards, '10101001', '').listed.map((w) => w.id)).toEqual(['10101001'])
    expect(searchWards(wards, '1010', '').total).toBe(2)
  })

  it('finds by municipality name in any case, and by municipality code', () => {
    expect(searchWards(wards, 'beta', '').total).toBe(1)
    expect(searchWards(wards, 'BBB', '').total).toBe(1)
  })

  it('finds by province name', () => {
    expect(searchWards(wards, 'gauteng', '').total).toBe(1)
  })

  it('needs every word to match', () => {
    expect(searchWards(wards, 'alpha gauteng', '').total).toBe(0)
  })

  it('narrows by province, and lists a whole province with no words', () => {
    expect(searchWards(wards, '', 'GT').total).toBe(1)
    expect(searchWards(wards, 'alpha', 'GT').total).toBe(0)
  })

  it('keeps ward-code order and caps the list but reports the full count', () => {
    const many = Array.from({ length: 120 }, (_, i) => ward(String(10000000 + i)))
    const result = searchWards(many, 'alpha', '')
    expect(result.total).toBe(120)
    expect(result.listed).toHaveLength(MAX_LISTED)
    expect(result.listed.map((w) => w.id)).toEqual(many.slice(0, MAX_LISTED).map((w) => w.id))
  })
})

describe('differenceSentence', () => {
  it('says below or above in the same words for every ward', () => {
    expect(differenceSentence(ward('1', { differencePct: -0.1604 }))).toBe(
      "The model estimate is 16.0% below Stats SA's ward-level estimate.",
    )
    expect(differenceSentence(ward('1', { differencePct: 0.5 }))).toBe(
      "The model estimate is 50.0% above Stats SA's ward-level estimate.",
    )
  })
  it('groups thousands above 1,000% and keeps the decimal point', () => {
    const sentence = differenceSentence(ward('1', { differencePct: 12.3456 })).replace(/\s/g, ' ')
    expect(sentence).toContain('1 234.6% above')
    expect(differenceSentence(ward('1', { differencePct: 9.994 }))).toContain('999.4%')
  })
  it('says about the same for a tiny gap', () => {
    expect(differenceSentence(ward('1', { differencePct: 0.0004 }))).toContain('about the same')
  })
  it('says no percentage is given when the reference is zero', () => {
    expect(differenceSentence(ward('1', { differencePct: null }))).toContain('no percentage difference')
  })
})

describe('municipal sorting and filtering', () => {
  const rows: MunicipalityRow[] = [
    { code: 'B', name: 'Alpha', estimate: 1, low: 1, high: 2, reference: 5 },
    { code: 'A', name: 'Zulu', estimate: 9, low: 1, high: 20, reference: 1 },
  ]
  it('sorts by code or name and leaves the input alone', () => {
    expect(sortMunicipalities(rows, 'code').map((r) => r.code)).toEqual(['A', 'B'])
    expect(sortMunicipalities(rows, 'name').map((r) => r.name)).toEqual(['Alpha', 'Zulu'])
    expect(rows[0]?.code).toBe('B')
  })
  it('filters by name or code', () => {
    expect(filterMunicipalities(rows, 'zul')).toHaveLength(1)
    expect(filterMunicipalities(rows, 'b')).toHaveLength(1)
  })
})
