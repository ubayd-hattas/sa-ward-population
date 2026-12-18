// The ward index the lookup page reads, and the search over it. No Node imports here: this file
// runs in the browser.
import { provinceName } from './provinces'

type WardRow = [
  string, // ward_id
  string, // ward_number
  string, // municipality_code
  string, // district_code
  string, // province_code
  number, // estimate
  number, // interval_low
  number, // interval_high
  number, // reference_population
  number | null, // difference_pct, a fraction: -0.1604 is 16.04% below
]

export interface WardIndex {
  release_version: string
  municipalities: Record<string, string>
  rows: WardRow[]
}

export interface Ward {
  id: string
  number: string
  municipalityCode: string
  municipalityName: string
  district: string
  province: string
  estimate: number
  low: number
  high: number
  reference: number
  differencePct: number | null
}

export function isWardIndex(value: unknown): value is WardIndex {
  if (typeof value !== 'object' || value === null) return false
  const v = value as Record<string, unknown>
  return (
    typeof v.release_version === 'string' &&
    typeof v.municipalities === 'object' &&
    v.municipalities !== null &&
    Array.isArray(v.rows) &&
    v.rows.every((r) => Array.isArray(r) && r.length === 10)
  )
}

export function toWards(index: WardIndex): Ward[] {
  return index.rows.map((r) => ({
    id: r[0],
    number: r[1],
    municipalityCode: r[2],
    municipalityName: index.municipalities[r[2]] ?? r[2],
    district: r[3],
    province: r[4],
    estimate: r[5],
    low: r[6],
    high: r[7],
    reference: r[8],
    differencePct: r[9],
  }))
}

export const MAX_LISTED = 50

export interface SearchResult {
  /** At most MAX_LISTED wards, in ward-code order. */
  listed: Ward[]
  total: number
}

function haystack(w: Ward): string {
  return [
    w.id,
    `ward ${w.number}`,
    w.municipalityCode,
    w.municipalityName,
    w.district,
    w.province,
    provinceName(w.province),
  ]
    .join(' ')
    .toLowerCase()
}

/**
 * Wards matching every word of the query, in ward-code order. Only the
 * municipality name is searched: the release carries no town or suburb names. A search with no words and no
 * province matches nothing, so the page starts empty.
 */
export function searchWards(wards: Ward[], query: string, province: string): SearchResult {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  if (words.length === 0 && province === '') return { listed: [], total: 0 }
  const matches = wards.filter(
    (w) =>
      (province === '' || w.province === province) &&
      words.every((word) => haystack(w).includes(word)),
  )
  return { listed: matches.slice(0, MAX_LISTED), total: matches.length }
}

/** The sentence about the gap to Stats SA's figure. Same words for every ward (W3). */
export function differenceSentence(w: Ward): string {
  if (w.differencePct === null) {
    return "Stats SA's ward-level estimate for this ward is 0, so no percentage difference is given."
  }
  const pct = Math.abs(w.differencePct * 100)
  const fixed = pct.toFixed(1)
  const [whole = '0', fraction = '0'] = fixed.split('.')
  // Group thousands like the other figures on the card, and keep the decimal point.
  const shown = `${Number(whole).toLocaleString('en-ZA')}.${fraction}`
  if (fixed === '0.0') {
    return "The model estimate is about the same as Stats SA's ward-level estimate."
  }
  const direction = w.differencePct < 0 ? 'below' : 'above'
  return `The model estimate is ${shown}% ${direction} Stats SA's ward-level estimate.`
}
