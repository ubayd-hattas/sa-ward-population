// Builds the site from the synthetic national release, then checks every built page and the whole
// out/ folder (decisions W3, W5, W7, W12, W14, W17, P23, L2).
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { beforeAll, describe, expect, it } from 'vitest'
import { DownloadsView } from '../src/components/DownloadsView'
import { AboutView } from '../src/components/AboutView'
import { MethodView } from '../src/components/MethodView'
import { MunicipalitiesView } from '../src/components/MunicipalitiesView'
import { OverviewView } from '../src/components/OverviewView'
import { DOWNLOAD_FILES } from '../src/lib/downloads'
import { FIGURES } from '../src/lib/figures'
import type { SiteManifest } from '../src/lib/site'
import { toWards } from '../src/lib/wards'
// @ts-expect-error plain JavaScript module without type declarations
import { checkOut } from '../scripts/check-out-lib.mjs'

const WEB = path.join(__dirname, '..')
const OUT = path.join(WEB, 'out')
const FIXTURE = path.join(WEB, 'fixtures', 'national-synthetic')
const NEXT_BIN = path.join(WEB, 'node_modules', 'next', 'dist', 'bin', 'next')
const PAGES = ['index.html', 'map/index.html', 'wards/index.html', 'municipalities/index.html', 'downloads/index.html', 'method/index.html', 'about/index.html', '404.html', '404/index.html', '_not-found/index.html']

function walk(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name)
    return entry.isDirectory() ? walk(full) : [full]
  })
}

function decodeHtml(text: string): string {
  return text
    .replace(/<!-- -->/g, '')
    .replace(/&#x27;|&#39;|&apos;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
}

/** The words a reader sees: no scripts, no tags. */
function visibleText(html: string): string {
  return html
    .replace(/<script[\s\S]*?<\/script>/g, ' ')
    .replace(/<style[\s\S]*?<\/style>/g, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' ')
}

/** The quoted phrases in the right-hand column of the wording table in responsible-ai.md. */
function bannedPhrases(): string[] {
  const text = fs.readFileSync(path.join(WEB, '..', 'docs', 'responsible-ai.md'), 'utf-8')
  const phrases: string[] = []
  let inTable = false
  for (const line of text.split('\n')) {
    const cells = line.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim())
    if (line.startsWith('|') && cells[0] === 'Write' && cells[1] === 'Do not write') {
      inTable = true
      continue
    }
    if (!inTable) continue
    if (!line.startsWith('|')) break
    for (const m of (cells[1] ?? '').matchAll(/"([^"]+)"/g)) {
      const phrase = m[1] ?? ''
      if (!/\bward X\b/.test(phrase)) phrases.push(phrase)
    }
  }
  return phrases
}

const fixtureManifest = JSON.parse(
  fs.readFileSync(path.join(FIXTURE, 'manifest.json'), 'utf-8'),
) as SiteManifest

let pages: { name: string; html: string; text: string }[] = []
let allFiles: string[] = []
const page = (name: string) => pages.find((p) => p.name === name)

beforeAll(() => {
  // The 2026-ward flag stays off here, whatever the shell has set.
  const env = { ...process.env, PILOT_USE_FIXTURE: '1', NEW_WARDS: '' }
  execFileSync(process.execPath, ['scripts/prepare-data.mjs'], { cwd: WEB, env, stdio: 'pipe' })
  execFileSync(process.execPath, [NEXT_BIN, 'build'], { cwd: WEB, env, stdio: 'pipe' })
  execFileSync(process.execPath, ['scripts/check-out.mjs'], { cwd: WEB, env, stdio: 'pipe' })
  allFiles = walk(OUT)
  pages = allFiles
    .filter((f) => f.endsWith('.html'))
    .map((f) => {
      const html = decodeHtml(fs.readFileSync(f, 'utf-8'))
      return { name: path.relative(OUT, f).replaceAll('\\', '/'), html, text: visibleText(html) }
    })
}, 300_000)

describe('the map in the normal build (L10, W20, P25)', () => {
  const names = () => allFiles.map((f) => path.relative(OUT, f).replaceAll('\\', '/'))

  it('holds the nine outline files, their index and the worker, and no other geometry', () => {
    const codes = ['EC', 'FS', 'GT', 'KZN', 'LIM', 'MP', 'NC', 'NW', 'WC']
    expect(names().filter((n) => /geojson|pmtiles|fgb|shp|gpkg|^outlines\//i.test(n)).sort()).toEqual(
      [...codes.map((c) => `outlines/${c}.geojson`), 'outlines/index.json'].sort(),
    )
    expect(names().filter((n) => n.startsWith('map-worker/'))).toEqual(['map-worker/maplibre-gl-worker.mjs'])
  })

  it('carries no trace of the private log error view', () => {
    expect(names().filter((n) => /residual|private/i.test(n))).toEqual([])
    const words = [/PRIVATE_MAP/, /private-map/i, /ward_residuals/, /residual-map/, /log error of the national/i]
    const hits: string[] = []
    for (const file of allFiles.filter((f) => /\.(html|txt|js|mjs|css|json|map)$/.test(f))) {
      const text = fs.readFileSync(file, 'utf-8')
      for (const word of words) if (word.test(text)) hits.push(`${path.relative(OUT, file)}: ${word}`)
    }
    expect(hits).toEqual([])
  })

  it('says what the map is, asks no other host for anything and has a no-script message', () => {
    const map = page('map/index.html')
    expect(map?.text).toContain('Ward map, 2022')
    expect(map?.text).toContain('The map needs JavaScript')
    const loads = [...(map?.html ?? '').matchAll(/<(?:script|link|img)[^>]+(?:src|href)="(https?:[^"]+)"/g)]
    expect(loads.map((m) => m[1])).toEqual([])
  })

  it('passes the postbuild check, and hosts no release file', () => {
    expect(checkOut(OUT)).toEqual([])
    const data = allFiles.filter((f) => path.relative(OUT, f).replaceAll('\\', '/').startsWith('data/')).map((f) => path.basename(f)).sort()
    expect(data).toEqual(['manifest.json', 'municipalities.json', 'wards.json'])
  })
})

describe('every built page', () => {
  it('builds the seven pages and the not-found pages', () => {
    expect(pages.map((p) => p.name).sort()).toEqual([...PAGES].sort())
  })

  it('can be indexed, except the not-found pages (P26 ended W5)', () => {
    for (const p of pages) {
      const tags = [...p.html.matchAll(/<meta name="robots" content="([^"]*)"/g)].map((m) => m[1]).join(' ')
      if (/404|_not-found/.test(p.name)) expect(tags, p.name).toMatch(/noindex/)
      else expect(tags, p.name).toBe('')
    }
  })

  it('no longer says the site is quiet or the release unpublished', () => {
    for (const p of pages) expect(p.text, p.name).not.toMatch(/not indexed|quiet|general sharing|links work once/i)
  })

  it('has no pilot label (W4 is retired for the national release)', () => {
    for (const p of pages) {
      expect(p.text, p.name).not.toMatch(/pilot/i)
      expect(p.text, p.name).not.toContain('Western Cape only')
    }
  })

  it('has 2022 in the title and the disclaimer line in the header', () => {
    for (const p of pages) {
      expect(p.html.match(/<title>([^<]*)<\/title>/)?.[1], p.name).toContain('2022')
      expect(p.html.match(/<header[\s\S]*?<\/header>/)?.[0], p.name).toContain(
        'Independent model estimate, not an official statistic',
      )
    }
  })

  it('shows the release date in the footer', () => {
    for (const p of pages) {
      expect(p.html.match(/<footer[\s\S]*?<\/footer>/)?.[0], p.name).toContain(
        `Release written: ${fixtureManifest.written}`,
      )
    }
  })

  it('says the data is synthetic', () => {
    for (const p of pages) expect(p.text, p.name).toContain('Synthetic test data')
  })

  it('has a skip link, a main landmark and seven nav links with 44px targets', () => {
    for (const p of pages) {
      expect(p.html, p.name).toContain('href="#main"')
      expect(p.html, p.name).toContain('id="main"')
      const nav = p.html.match(/<nav aria-label="Main"[\s\S]*?<\/nav>/)?.[0] ?? ''
      expect(nav.match(/<a /g)?.length, p.name).toBe(7)
      expect(nav.match(/min-h-\[44px\]/g)?.length, p.name).toBe(7)
    }
  })

  it('uses none of the phrases responsible-ai.md bans', () => {
    const phrases = bannedPhrases()
    expect(phrases.length).toBeGreaterThan(5)
    for (const p of pages) {
      for (const phrase of phrases) {
        expect(p.text.toLowerCase(), `${p.name}: ${phrase}`).not.toContain(phrase.toLowerCase())
      }
    }
  })

  it('never mentions the constrained estimate or the private release folder (W14)', () => {
    for (const p of pages) {
      expect(p.html, p.name).not.toMatch(/constrained|release-private/i)
    }
  })

  it('serves a robots.txt that allows crawling, on every path', () => {
    const robots = fs.readFileSync(path.join(OUT, 'robots.txt'), 'utf-8')
    expect(robots).toMatch(/User-agent: \*/)
    expect(robots).not.toMatch(/^Disallow:\s*\/\S*/m)
  })

  it('copies vercel.json with the two header rules, and no X-Robots-Tag', () => {
    const config = JSON.parse(fs.readFileSync(path.join(OUT, 'vercel.json'), 'utf-8'))
    const headers = Object.fromEntries(
      config.headers[0].headers.map((h: { key: string; value: string }) => [h.key, h.value]),
    )
    expect(headers).toEqual({
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'strict-origin-when-cross-origin',
    })
  })
})

describe('overview page', () => {
  it('lists all nine provinces with their ward counts', () => {
    const html = page('index.html')?.html ?? ''
    for (const name of ['Western Cape', 'Eastern Cape', 'Northern Cape', 'Free State', 'KwaZulu-Natal', 'North West', 'Gauteng', 'Mpumalanga', 'Limpopo']) {
      expect(html).toContain(name)
    }
    expect(html).toMatch(/Western Cape<\/th><td[^>]*>4<\/td>/)
  })

  it('says whether the interval held, as measured, and not as guaranteed', () => {
    const text = page('index.html')?.text ?? ''
    expect(text).toContain('fell inside the model’s 90% interval for 83.3% of them')
    expect(text).toContain('not guaranteed')
  })
})

describe('ward lookup page', () => {
  const html = () => page('wards/index.html')?.html ?? ''

  it('has a labelled search box and a province list with all nine provinces', () => {
    expect(html()).toMatch(/<label[^>]*for="ward-query"[^>]*>Ward code or municipality name<\/label>/)
    expect(html()).toMatch(/<label[^>]*for="ward-province"/)
    expect(html().match(/<option value="[A-Z]+">/g)?.length).toBe(9)
    expect(html()).toContain('All nine provinces')
  })

  it('starts in the loading state, with a no-script fallback to the downloads', () => {
    expect(page('wards/index.html')?.text).toContain('Loading the ward list.')
    expect(html()).toContain('needs JavaScript')
  })

  it('says town and suburb names are not searchable, and never calls a municipality a place name', () => {
    const text = page('wards/index.html')?.text ?? ''
    expect(text).toContain('Town and suburb names are not in the release')
    expect(text).not.toContain('place name')
  })

  it('shows no ward figure before a ward is chosen', () => {
    expect(html()).not.toContain('Model estimate, 2022')
  })
})

describe('municipality table page', () => {
  const html = () => page('municipalities/index.html')?.html ?? ''

  it('renders every municipality in code order with estimate, interval and Stats SA figure in separate columns', () => {
    const table = html().match(/<table[\s\S]*?<\/table>/)?.[0] ?? ''
    expect(table.match(/<tbody>[\s\S]*<\/tbody>/)?.[0].match(/<tr/g)?.length).toBe(9)
    for (const heading of ['Model estimate', 'Model 90% interval', 'Stats SA figure (reference)']) {
      expect(table).toContain(heading)
    }
    const codes = [...table.matchAll(/<th scope="row"[^>]*>(SYN\d)<\/th>/g)].map((m) => m[1])
    expect(codes).toEqual(['SYN1', 'SYN2', 'SYN3', 'SYN4', 'SYN5', 'SYN6', 'SYN7', 'SYN8', 'SYN9'])
  })

  it('has no difference column, no rank and no top or bottom list (W3)', () => {
    const text = page('municipalities/index.html')?.text ?? ''
    expect(html()).not.toMatch(/difference_pct|<th[^>]*>[^<]*(Difference|Rank|Gap)/i)
    expect(text).not.toMatch(/\b(top \d+|bottom \d+|largest gap|biggest)\b/i)
    expect(text).not.toMatch(/\bsorted by (difference|gap)\b/i)
  })

  it('offers sort by code or name only, with a labelled filter', () => {
    expect(html()).toContain('Filter by name or code')
    expect(html()).toMatch(/aria-pressed="true"[^>]*>Code</)
    expect(html()).toMatch(/aria-pressed="false"[^>]*>Name</)
  })
})

describe('downloads page', () => {
  const html = () => page('downloads/index.html')?.html ?? ''

  it('links the seven public files under their frozen names, with their hashes', () => {
    expect(DOWNLOAD_FILES.map((f) => f.name)).toEqual([
      'ward_estimates_2022.csv',
      'ward_estimates_2022.parquet',
      'municipality_estimates_2022.csv',
      'municipality_estimates_2022.parquet',
      'schema.json',
      'manifest.json',
      'LICENSE-DATA.md',
    ])
    for (const file of DOWNLOAD_FILES) {
      expect(html()).toContain(`/releases/download/vsynthetic-0.0.0/${file.name}"`)
    }
    expect(html()).toContain(fixtureManifest.files['ward_estimates_2022.csv'] ?? 'missing')
    expect(html()).not.toContain('Listed in the manifest')
    expect(html()).toContain('The files are hosted on GitHub, not on this site.')
  })

  it('links nothing from the private folder and adds no file', () => {
    const links = [...html().matchAll(/href="([^"]+)"/g)].map((m) => m[1] ?? '').filter((h) => /releases\/download/.test(h))
    expect(links).toHaveLength(7)
  })
})

describe('method page: caveats and the width tail, from results.md figures', () => {
  const text = () => page('method/index.html')?.text ?? ''

  it('states the width tail exactly as results.md does', () => {
    const t = text()
    expect(t).toContain(`${FIGURES.medianWidthPercent}% of the estimate`)
    expect(t).toContain(`${FIGURES.tail10Percent}% of the estimate`)
    expect(t).toContain(`${FIGURES.tail1Percent}% of the estimate`)
    expect(t).toContain(`${FIGURES.widestTimes} times as wide as its estimate`)
    expect(t).toContain('interpolated')
  })

  it('carries the caveat for the 33 pooled wards, covering intervals and differences, in neutral wording', () => {
    const t = text()
    expect(t).toContain('Together they hold 33 wards')
    expect(t).toContain('978% of the estimate')
    expect(t).toContain('63.6%')
    expect(t).toContain('24.2%')
    expect(t).toContain('difference_pct')
    expect(t).toContain('does not say which figure is closer')
  })

  it('does not quote the leave-one-province-out tail figures or name the pooled types', () => {
    const t = text()
    for (const figure of ['207%', '682%', '23.3 times', '110%']) expect(t).not.toContain(figure)
    expect(t).not.toMatch(/high.rise|sparse/i)
  })
})

describe('withheld municipal figures (W17)', () => {
  const withheld: SiteManifest = {
    ...fixtureManifest,
    municipal_published: false,
    metrics: { interval_coverage: fixtureManifest.metrics.interval_coverage },
  }

  it('shows a clear withheld state instead of a table', () => {
    const html = renderToStaticMarkup(createElement(MunicipalitiesView, { manifest: withheld, rows: null }))
    expect(html).toContain('Municipal figures are withheld in this release')
    expect(html).not.toContain('<table')
  })

  it('lists no municipal file on the downloads page and says why', () => {
    const html = renderToStaticMarkup(createElement(DownloadsView, { manifest: withheld }))
    expect(html).not.toContain('municipality_estimates_2022')
    expect(html).toContain('withheld')
    expect(html).toContain('ward_estimates_2022.csv')
  })

  it('does not describe or link the municipal table on the method and about pages', () => {
    const method = renderToStaticMarkup(createElement(MethodView, { municipal: false }))
    const about = renderToStaticMarkup(createElement(AboutView, { manifest: withheld }))
    for (const html of [method, about]) {
      // A rendered Link has no trailing slash, so match the path alone.
      expect(html).not.toContain('/municipalities')
      expect(html).not.toMatch(/municipal (table|estimate|totals)/i)
    }
    expect(method).not.toContain('Municipal totals')
    expect(method).toContain('href="/wards"')
    const published = renderToStaticMarkup(createElement(MethodView, { municipal: true }))
    expect(published).toContain('Municipal totals')
    expect(published).toContain('href="/municipalities"')
  })

  it('says so in the overview summary', () => {
    const wards = toWards({ release_version: 'x', municipalities: { A: 'A' }, rows: [['11111111', '1', 'A', 'DC1', 'WC', 10, 5, 20, 11, null]] })
    const html = renderToStaticMarkup(createElement(OverviewView, { manifest: withheld, wards }))
    expect(html).toContain('Municipal figures are withheld in this release')
    expect(html).not.toContain('data-municipal-summary')
  })
})
