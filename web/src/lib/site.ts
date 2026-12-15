// Reads the files web/scripts/prepare-data.mjs wrote to web/public/data, at build time.
import fs from 'node:fs'
import path from 'node:path'
import { isWardIndex, toWards, type Ward } from './wards'
import { toMunicipalities, type MunicipalityIndex, type MunicipalityRow } from './municipalities'

export interface IntervalCoverage {
  level: number
  wards: number
  covered: number
  below: number
  above: number
  coverage: number
  median_width_pct: number
}

export interface MunicipalSummary {
  municipalities: number
  inside: number
  below: number
  above: number
  coverage: number
  median_width_pct: number
}

export interface SiteManifest {
  release_version: string
  written: string
  git_commit: string
  disclaimer: string
  files: Record<string, string>
  municipal_published: boolean
  metrics: {
    interval_coverage: IntervalCoverage[]
    municipal_summary?: MunicipalSummary
  }
}

export class DataError extends Error {
  constructor(message: string) {
    super(`Site data: ${message}`)
    this.name = 'DataError'
  }
}

const DATA_DIR = path.join(process.cwd(), 'public', 'data')

function readJson(name: string): unknown {
  const file = path.join(DATA_DIR, name)
  if (!fs.existsSync(file)) {
    throw new DataError(
      `${name} is missing from web/public/data. Run "npm run prepare-data" ` +
        '(set NATIONAL_RELEASE_DIR, or PILOT_USE_FIXTURE=1 for the synthetic fixture).',
    )
  }
  return JSON.parse(fs.readFileSync(file, 'utf-8'))
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function parseManifest(raw: unknown): SiteManifest {
  if (
    !isRecord(raw) ||
    typeof raw.release_version !== 'string' ||
    typeof raw.written !== 'string' ||
    typeof raw.disclaimer !== 'string' ||
    typeof raw.municipal_published !== 'boolean' ||
    !isRecord(raw.files) ||
    !isRecord(raw.metrics) ||
    !Array.isArray(raw.metrics.interval_coverage)
  ) {
    throw new DataError('manifest.json is missing a field the site needs.')
  }
  const hasSummary = isRecord(raw.metrics.municipal_summary)
  if (hasSummary !== raw.municipal_published) {
    throw new DataError('manifest.json: municipal_published and municipal_summary disagree.')
  }
  return raw as unknown as SiteManifest
}

export function loadManifest(): SiteManifest {
  return parseManifest(readJson('manifest.json'))
}

export function loadWards(): Ward[] {
  const raw = readJson('wards.json')
  if (!isWardIndex(raw)) throw new DataError('wards.json is not a ward index.')
  return toWards(raw)
}

/** The municipal rows in code order, or null when the release withholds them (W17). */
export function loadMunicipalities(manifest: SiteManifest): MunicipalityRow[] | null {
  if (!manifest.municipal_published) return null
  const raw = readJson('municipalities.json')
  if (!isRecord(raw) || !Array.isArray(raw.rows)) {
    throw new DataError('municipalities.json is not a municipal index.')
  }
  return toMunicipalities(raw as unknown as MunicipalityIndex)
}

/** The 90% row of the manifest's interval coverage, or throws. */
export function interval90(manifest: SiteManifest): IntervalCoverage {
  const row = manifest.metrics.interval_coverage.find((r) => r.level === 0.9)
  if (!row) throw new DataError('manifest.json has no 90% interval coverage row.')
  return row
}

/** True for the invented numbers in the test fixture. The site says so on every page. */
export function isSynthetic(manifest: SiteManifest): boolean {
  return manifest.release_version.startsWith('synthetic')
}

export function wardCounts(wards: Ward[]): Record<string, number> {
  const counts: Record<string, number> = {}
  for (const w of wards) counts[w.province] = (counts[w.province] ?? 0) + 1
  return counts
}
