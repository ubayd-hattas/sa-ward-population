export interface MunicipalityRow {
  code: string
  name: string
  estimate: number
  low: number
  high: number
  reference: number
}

export interface MunicipalityIndex {
  release_version: string
  rows: [string, string, number, number, number, number][]
}

export function toMunicipalities(index: MunicipalityIndex): MunicipalityRow[] {
  return index.rows.map(([code, name, estimate, low, high, reference]) => ({
    code,
    name,
    estimate,
    low,
    high,
    reference,
  }))
}

export type SortKey = 'code' | 'name'

/** Sorting is by code or by name only (W3): there is no other key. */
export function sortMunicipalities(rows: MunicipalityRow[], key: SortKey): MunicipalityRow[] {
  const copy = [...rows]
  if (key === 'name') copy.sort((a, b) => a.name.localeCompare(b.name, 'en-ZA'))
  else copy.sort((a, b) => (a.code < b.code ? -1 : a.code > b.code ? 1 : 0))
  return copy
}

export function filterMunicipalities(rows: MunicipalityRow[], query: string): MunicipalityRow[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  return rows.filter((r) => words.every((w) => `${r.code} ${r.name}`.toLowerCase().includes(w)))
}
