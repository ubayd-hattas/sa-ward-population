import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  MUNICIPAL_COLUMNS,
  PrepareDataError,
  WARD_COLUMNS,
  buildSiteData,
  isPrivatePath,
  parseCsv,
  prepareSiteData,
  // @ts-expect-error plain JavaScript module without type declarations
} from '../scripts/prepare-site-data-lib.mjs'

const FIXTURE = path.join(__dirname, '..', 'fixtures', 'national-synthetic')
let work: string

beforeEach(() => {
  work = fs.mkdtempSync(path.join(os.tmpdir(), 'national-prepare-'))
})
afterEach(() => {
  fs.rmSync(work, { recursive: true, force: true })
})

/** A copy of the fixture release, which the test then edits. */
function copyFixture(name = 'release'): string {
  const dir = path.join(work, name)
  fs.cpSync(FIXTURE, dir, { recursive: true })
  return dir
}

function editManifest(dir: string, change: (m: Record<string, unknown>) => void): void {
  const file = path.join(dir, 'manifest.json')
  const manifest = JSON.parse(fs.readFileSync(file, 'utf-8'))
  change(manifest)
  fs.writeFileSync(file, JSON.stringify(manifest))
}

describe('parseCsv', () => {
  it('reads plain rows', () => {
    expect(parseCsv('a,b\n1,2\n')).toEqual([['a', 'b'], ['1', '2']])
  })
  it('keeps a comma inside quotes', () => {
    expect(parseCsv('a,b\n"x, y",2\n')[1]).toEqual(['x, y', '2'])
  })
  it('reads a doubled quote as one quote', () => {
    expect(parseCsv('a\n"say ""hi"""\n')[1]).toEqual(['say "hi"'])
  })
  it('reads CRLF line ends and a final line with no end', () => {
    expect(parseCsv('a,b\r\n1,2\r\n3,4')).toEqual([['a', 'b'], ['1', '2'], ['3', '4']])
  })
  it('keeps an empty last field, as in an empty difference_pct', () => {
    expect(parseCsv('a,b\n1,\n')[1]).toEqual(['1', ''])
  })
  it('keeps a newline inside quotes', () => {
    expect(parseCsv('a\n"x\ny"\n')[1]).toEqual(['x\ny'])
  })
  it('drops a byte order mark', () => {
    expect(parseCsv('\uFEFFa,b\n1,2\n')[0]).toEqual(['a', 'b'])
  })
  it('refuses a quote that never closes', () => {
    expect(() => parseCsv('a\n"oops\n')).toThrow(PrepareDataError)
  })
})

describe('buildSiteData on the synthetic release', () => {
  const data = buildSiteData(FIXTURE)

  it('reads 12 wards in code order, in all nine provinces', () => {
    expect(data.wards.rows).toHaveLength(12)
    const ids = data.wards.rows.map((r: string[]) => r[0])
    expect(ids).toEqual([...ids].sort())
    const provinces = new Set(data.wards.rows.map((r: string[]) => r[4]))
    expect(provinces.size).toBe(9)
  })

  it('keeps a municipality name that holds a comma', () => {
    expect(Object.values(data.wards.municipalities)).toContain('Synthetic, Quoted Municipality')
  })

  it('keeps a null difference where the CSV has none, and a zero reference', () => {
    const empty = data.wards.rows.filter((r: (string | number | null)[]) => r[9] === null)
    expect(empty).toHaveLength(2)
  })

  it('leaves the settlement type out, so every ward card is alike (W3)', () => {
    expect(data.wards.columns).not.toContain('settlement_type')
    expect(JSON.stringify(data.wards)).not.toContain('rural_village')
  })

  it('reads the nine municipalities', () => {
    expect(data.municipalities?.rows).toHaveLength(9)
  })

  it('keeps only the allowed manifest keys', () => {
    expect(Object.keys(data.manifest).sort()).toEqual(
      [
        'disclaimer',
        'files',
        'git_commit',
        'metrics',
        'municipal_published',
        'release_version',
        'title',
        'written',
      ].sort(),
    )
  })
})

describe('buildSiteData refusals', () => {
  it('refuses a folder under private/ or release-private/', () => {
    for (const part of ['private', 'release-private']) {
      const dir = path.join(work, part, 'v1.0.0')
      fs.cpSync(FIXTURE, dir, { recursive: true })
      expect(() => buildSiteData(dir)).toThrow(/private folder/)
    }
  })

  it('flags private paths in either slash style and any case', () => {
    expect(isPrivatePath('a/release-private/b')).toBe(true)
    expect(isPrivatePath('a\\Private\\b')).toBe(true)
    expect(isPrivatePath('data/release/v1.0.0')).toBe(false)
  })

  it('refuses a ward table with a constrained column (W14)', () => {
    const dir = copyFixture()
    const file = path.join(dir, 'ward_estimates_2022.csv')
    const text = fs.readFileSync(file, 'utf-8')
    fs.writeFileSync(file, text.replace('kind', 'estimate_constrained'))
    expect(() => buildSiteData(dir)).toThrow(/constrained/)
  })

  it('refuses a column list that is not the frozen one (P23)', () => {
    const dir = copyFixture()
    const file = path.join(dir, 'ward_estimates_2022.csv')
    fs.writeFileSync(file, fs.readFileSync(file, 'utf-8').replace('difference_pct', 'gap'))
    expect(() => buildSiteData(dir)).toThrow(/frozen/)
  })

  it('refuses an estimate outside its own interval', () => {
    const dir = copyFixture()
    const file = path.join(dir, 'ward_estimates_2022.csv')
    fs.writeFileSync(file, fs.readFileSync(file, 'utf-8').replace('99900002,2020,2,SYN1,Synthetic Municipality 1,DC1,WC,2022,1274,700', '99900002,2020,2,SYN1,Synthetic Municipality 1,DC1,WC,2022,1274,1300'))
    expect(() => buildSiteData(dir)).toThrow(/outside its own interval/)
  })

  it('refuses a repeated ward code', () => {
    const dir = copyFixture()
    const file = path.join(dir, 'ward_estimates_2022.csv')
    fs.writeFileSync(file, fs.readFileSync(file, 'utf-8').replace('99900002,', '99900001,'))
    expect(() => buildSiteData(dir)).toThrow(/repeats/)
  })

  it('refuses a missing ward table', () => {
    const dir = copyFixture()
    fs.rmSync(path.join(dir, 'ward_estimates_2022.csv'))
    expect(() => buildSiteData(dir)).toThrow(/Missing/)
  })

  it('refuses a manifest whose published flag and municipal summary disagree (W17)', () => {
    const dir = copyFixture()
    editManifest(dir, (m) => {
      delete (m.metrics as Record<string, unknown>).municipal_summary
    })
    expect(() => buildSiteData(dir)).toThrow(/disagree/)
  })

  it('refuses a missing municipal file when the manifest says published', () => {
    const dir = copyFixture()
    fs.rmSync(path.join(dir, 'municipality_estimates_2022.csv'))
    expect(() => buildSiteData(dir)).toThrow(/Missing/)
  })

  it('refuses a municipal file left in a withheld release', () => {
    const dir = copyFixture()
    editManifest(dir, (m) => {
      m.municipal_published = false
      delete (m.metrics as Record<string, unknown>).municipal_summary
    })
    expect(() => buildSiteData(dir)).toThrow(/withheld/)
  })

  it('has the frozen column lists', () => {
    expect(WARD_COLUMNS).toHaveLength(16)
    expect(MUNICIPAL_COLUMNS).toHaveLength(10)
  })
})

describe('a withheld release (W17)', () => {
  function withheldRelease(): string {
    const dir = copyFixture('withheld')
    fs.rmSync(path.join(dir, 'municipality_estimates_2022.csv'))
    editManifest(dir, (m) => {
      m.municipal_published = false
      delete (m.metrics as Record<string, unknown>).municipal_summary
      const files = m.files as Record<string, string>
      delete files['municipality_estimates_2022.csv']
      delete files['municipality_estimates_2022.parquet']
    })
    return dir
  }

  it('builds with no municipal data', () => {
    const data = buildSiteData(withheldRelease())
    expect(data.municipalities).toBeNull()
    expect(data.wards.rows).toHaveLength(12)
  })

  it('writes no municipalities.json', () => {
    const dest = path.join(work, 'dest')
    prepareSiteData({ sourceDir: withheldRelease(), fixtureDir: FIXTURE, destDir: dest, useFixture: false })
    expect(fs.readdirSync(dest).sort()).toEqual(['manifest.json', 'wards.json'])
  })
})

describe('prepareSiteData', () => {
  it('writes three files from the fixture and clears old ones', () => {
    const dest = path.join(work, 'dest')
    fs.mkdirSync(dest)
    fs.writeFileSync(path.join(dest, 'old.json'), '{}')
    prepareSiteData({ sourceDir: '/nowhere', fixtureDir: FIXTURE, destDir: dest, useFixture: true })
    expect(fs.readdirSync(dest).sort()).toEqual(['manifest.json', 'municipalities.json', 'wards.json'])
  })
})
