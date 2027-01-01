// The 2026-ward index, the words shown for a ward and the ?ward= address. No Node imports here:
// this file runs in the browser. Wording: docs/notes/new-wards-files.md.
import { count } from './format'
import { provinceName } from './provinces'

export const NEW_WARDS_URL = '/data/new-wards/new-wards.json'

export const CARRIED_LABEL = "Stats SA's 2022 figure, carried to the 2026 ward"
export const MODEL_LABEL = 'Model estimate, 2022, on the 2026 ward'
export const BESIDE_EVERY_FIGURE =
  '2022 people on 2026 boundaries. Areas that have grown since will be too low.'
export const UNCHANGED_NOTE =
  "This ward's boundary did not change. This is Stats SA's own 2022 figure."
export const MOVED_WHOLE_NOTE = 'This ward was made with almost no splitting, so no range is given.'
export const ZERO_NOTE = 'No range is given for a figure of 0.'
export const RANGE_MEANING =
  "The range is based on how far this method was from Stats SA's own realigned 2011 figures on " +
  'the 2016 wards. It leaves out errors in the 2022 source figures. We do not know that 90% of ' +
  '2026 wards fall inside it.'
export const SOURCE_NOTE =
  "The carried figure starts from Stats SA's figures for the 2020 wards. Where one of those looks too " +
  'low or too high for the area, the carried figure will too.'
export const VERY_UNCERTAIN_NOTE =
  'The carried figure is very uncertain. This describes wards of this kind. It says nothing about this ward alone.'
export const NOT_INDEPENDENT_NOTE =
  'The model was trained on Stats SA figures from other districts, so agreement between the two ' +
  'is not independent confirmation.'
export const DIFFERENCE_NOTE =
  'A difference shows that two methods disagree. It does not show which is closer.'
export const UNMEASURED_NOTE = 'How often this interval holds on the new wards cannot be measured.'
export const USE_LINE =
  'For planning services, read beside official figures. Not for deciding on their own how funds ' +
  'or services are allocated, and not for ward delimitation, election results or claims about a ' +
  'party.'
export const PRIOR_WORK_URL = 'https://ddekadt.com/elections/sa-2026/'

export type Basis = 'unchanged' | 'moved_whole' | 'split'
export type ModelNote = 'not_run' | 'spans_folds' | 'withheld'

export const MODEL_NOTES: Record<ModelNote, string> = {
  spans_folds: 'No model estimate: this ward spans areas the model was trained on.',
  not_run: 'No model estimate yet.',
  withheld: 'No model estimate: it did not pass the checks set for it.',
}

export interface Source {
  wardId2020: string
  share: number
  people: number
}

export interface NewWard {
  id: string
  number: number
  municipality: string
  municipalityName: string
  province: string
  carried: number
  range: { low: number; high: number } | null
  basis: Basis
  veryUncertain: boolean
  model: { estimate: number; low: number; high: number } | null
  modelNote: ModelNote | null
  sources: Source[]
}

export interface SmallWards {
  under: number
  coverage: number
}

export interface NewWards {
  version: string
  /** Weak province code to the share of its wards inside the range when it was held out. */
  weakProvinces: Record<string, number>
  /** Wards with a figure under `under`, and their share inside the range in the test. */
  smallWards: SmallWards | null
  /** In ward-code order. */
  wards: NewWard[]
}

type WardRow = [
  string, // ward_id
  number, // ward_number
  string, // municipality_code
  string, // municipality_name
  string, // province_code
  number, // carried_2022
  number | null, // carried_low
  number | null, // carried_high
  Basis,
  boolean, // very_uncertain
  number | null, // model_estimate
  number | null, // model_low
  number | null, // model_high
  ModelNote | null,
]

type SourceRow = [string, string, number, number] // 2026 id, 2020 id, share, people

function isRows(value: unknown, width: number): boolean {
  return Array.isArray(value) && value.every((row) => Array.isArray(row) && row.length === width)
}

/** The index prepare-data wrote, which has already checked every value. Null when misshapen. */
export function parseNewWards(value: unknown): NewWards | null {
  if (typeof value !== 'object' || value === null) return null
  const v = value as Record<string, unknown>
  if (
    typeof v.version !== 'string' ||
    typeof v.weak_province_coverage !== 'object' ||
    v.weak_province_coverage === null ||
    !isRows(v.rows, 14) ||
    !isRows(v.sources, 4)
  ) {
    return null
  }
  const sources = new Map<string, Source[]>()
  for (const [to, wardId2020, share, people] of v.sources as SourceRow[]) {
    const list = sources.get(to) ?? []
    list.push({ wardId2020, share, people })
    sources.set(to, list)
  }
  const wards = (v.rows as WardRow[]).map((row): NewWard => {
    const [id, number, municipality, municipalityName, province, carried, low, high] = row
    const [basis, veryUncertain, estimate, modelLow, modelHigh, modelNote] = [
      row[8], row[9], row[10], row[11], row[12], row[13],
    ]
    return {
      id,
      number,
      municipality,
      municipalityName,
      province,
      carried,
      range: low === null || high === null ? null : { low, high },
      basis,
      veryUncertain,
      model:
        estimate === null || modelLow === null || modelHigh === null
          ? null
          : { estimate, low: modelLow, high: modelHigh },
      modelNote,
      sources: sources.get(id) ?? [],
    }
  })
  return {
    version: v.version,
    weakProvinces: v.weak_province_coverage as Record<string, number>,
    smallWards: (v.small_wards ?? null) as SmallWards | null,
    wards,
  }
}

/** The line under the carried figure. */
export function carriedLine(ward: NewWard): string {
  if (ward.basis === 'unchanged') return UNCHANGED_NOTE
  if (ward.basis === 'moved_whole') return MOVED_WHOLE_NOTE
  if (!ward.range) return ZERO_NOTE
  return `Range: ${count(ward.range.low)} to ${count(ward.range.high)} people.`
}

const inHundred = (share: number) => Math.floor(Math.round(share * 1000) / 10)

/** Small wards outside the weak provinces, which have a note of their own. */
export function smallWardNote(
  small: SmallWards | null,
  weakProvinces: Record<string, number>,
  ward: NewWard,
): string | null {
  if (!small || ward.carried >= small.under || weakProvinces[ward.province] !== undefined) return null
  return (
    `In our test, ${inHundred(small.coverage)} in 100 wards with a figure under ` +
    `${count(small.under)} fell inside this range. The target is 90, so the range is too narrow here.`
  )
}

/** A province whose held-out coverage was under 80% is named wherever a range is shown. */
export function weakProvinceNote(
  weakProvinces: Record<string, number>,
  province: string,
): string | null {
  const codes = Object.keys(weakProvinces).sort()
  if (codes.length === 0) return null
  const share = weakProvinces[province]
  if (share !== undefined) {
    return (
      `In our test, ${inHundred(share)} in 100 wards in ${provinceName(province)} fell ` +
      'inside this range. The target is 90, so the range is too narrow here.'
    )
  }
  const names = codes.map(provinceName).join(' and ')
  return `When each province was held out in testing, under 80% of wards fell inside the range in ${names}.`
}

export function shareText(share: number): string {
  // A listed share moved someone, so a share written as 0.0000 is small, not nothing.
  if (share < 0.001) return 'under 0.1%'
  return `${(share * 100).toFixed(1)}%`
}

/** The municipalities of each province: provinces in first-seen order, municipalities by name. */
export function municipalitiesByProvince(
  wards: NewWard[],
): { province: string; municipalities: { code: string; name: string }[] }[] {
  const byProvince = new Map<string, Map<string, string>>()
  for (const w of wards) {
    const set = byProvince.get(w.province) ?? new Map<string, string>()
    set.set(w.municipality, w.municipalityName)
    byProvince.set(w.province, set)
  }
  return [...byProvince].map(([province, set]) => ({
    province,
    municipalities: [...set]
      .map(([code, name]) => ({ code, name }))
      .sort((a, b) => a.name.localeCompare(b.name) || a.code.localeCompare(b.code)),
  }))
}

export function wardsIn(wards: NewWard[], municipality: string): NewWard[] {
  return wards.filter((w) => w.municipality === municipality).sort((a, b) => a.number - b.number)
}

/** The ward code asked for in the address, or null when it names none. */
export function wardFromSearch(search: string): string | null {
  return new URLSearchParams(search).get('ward')?.trim() || null
}

/** The same address with its ward set, or removed when `id` is null. */
export function hrefWithWard(href: string, id: string | null): string {
  const url = new URL(href)
  if (id === null) url.searchParams.delete('ward')
  else url.searchParams.set('ward', id)
  url.hash = ''
  return url.toString()
}
