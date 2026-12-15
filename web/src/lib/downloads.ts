import { RELEASE_REPO } from './figures'

export interface DownloadFile {
  name: string
  what: string
  municipal: boolean
}

// The public release files under their frozen names (decision P23). Nothing else is listed:
// the private constrained file is not published (W14).
export const DOWNLOAD_FILES: DownloadFile[] = [
  {
    name: 'ward_estimates_2022.csv',
    what: 'One row per 2020 ward: model estimate, 90% interval, Stats SA reference figure and difference, settlement type. Sorted by ward code.',
    municipal: false,
  },
  {
    name: 'ward_estimates_2022.parquet',
    what: 'The same ward rows and types, as Parquet.',
    municipal: false,
  },
  {
    name: 'municipality_estimates_2022.csv',
    what: 'One row per municipality: model estimate, 90% interval and Stats SA reference figure. Sorted by municipality code.',
    municipal: true,
  },
  {
    name: 'municipality_estimates_2022.parquet',
    what: 'The same municipal rows and types, as Parquet.',
    municipal: true,
  },
  {
    name: 'schema.json',
    what: 'Every column with its type, unit, description and constraints, and what the release leaves out and why.',
    municipal: false,
  },
  {
    name: 'manifest.json',
    what: 'Release version, date, source commit and the SHA-256 of each file.',
    municipal: false,
  },
  {
    name: 'LICENSE-DATA.md',
    what: 'The data licence: CC BY-NC 4.0 for this project’s columns, and Stats SA’s terms for its figures.',
    municipal: false,
  },
]

export function downloadUrl(releaseVersion: string, name: string): string {
  return `${RELEASE_REPO}/releases/download/v${releaseVersion}/${name}`
}

/** The files to list: the municipal ones only when the release publishes them (W17). */
export function filesFor(municipalPublished: boolean): DownloadFile[] {
  return DOWNLOAD_FILES.filter((f) => municipalPublished || !f.municipal)
}
