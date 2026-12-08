// Builds the site from the synthetic fixture, then checks every built page and the whole out/
// folder (decisions W4, W5, W7, L2, O2, P7).
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { beforeAll, describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript module without type declarations
import { checkOut } from '../scripts/check-out-lib.mjs'

const WEB = path.join(__dirname, '..')
const OUT = path.join(WEB, 'out')
const NEXT_BIN = path.join(WEB, 'node_modules', 'next', 'dist', 'bin', 'next')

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

let pages: { name: string; html: string }[] = []
let allFiles: string[] = []
let pilotNotice = ''

beforeAll(() => {
  const env = { ...process.env, PILOT_USE_FIXTURE: '1' }
  execFileSync(process.execPath, ['scripts/prepare-data.mjs'], { cwd: WEB, env, stdio: 'pipe' })
  execFileSync(process.execPath, [NEXT_BIN, 'build'], { cwd: WEB, env, stdio: 'pipe' })
  allFiles = walk(OUT)
  pages = allFiles
    .filter((f) => f.endsWith('.html'))
    .map((f) => ({
      name: path.relative(OUT, f).replaceAll('\\', '/'),
      html: decodeHtml(fs.readFileSync(f, 'utf-8')),
    }))
  const results = JSON.parse(
    fs.readFileSync(path.join(WEB, 'fixtures', 'pilot-synthetic', 'results.json'), 'utf-8'),
  )
  pilotNotice = results.pilot_notice
}, 300_000)

describe('the normal build has no private map (decision P11)', () => {
  const TEXT = /\.(html|txt|js|css|json|map)$/

  it('has no /map route', () => {
    const names = allFiles.map((f) => path.relative(OUT, f).replaceAll('\\', '/'))
    expect(names.filter((n) => n.startsWith('map/') || n.startsWith('map-worker/'))).toEqual([])
    expect(names.filter((n) => n.startsWith('private-map/'))).toEqual([])
  })

  it('has no geometry file and no private-map data', () => {
    const names = allFiles.map((f) => f.toLowerCase())
    expect(names.filter((n) => /\.(geojson|pmtiles|fgb|shp|gpkg)$/.test(n))).toEqual([])
    expect(names.filter((n) => /wards_wc_simplified|ward_estimates|ward_residuals/.test(n))).toEqual([])
  })

  it('carries no MapLibre code, no flag name and no banner text in any file', () => {
    const words = [
      /maplibre/i,
      /PRIVATE_MAP/,
      /private-map/i,
      /wards_wc_simplified/,
      /ward_residuals/,
      /MDB ward geometry/,
    ]
    const hits: string[] = []
    for (const file of allFiles.filter((f) => TEXT.test(f))) {
      const text = fs.readFileSync(file, 'utf-8')
      for (const word of words) {
        if (word.test(text)) hits.push(`${path.relative(OUT, file)}: ${word}`)
      }
    }
    expect(hits).toEqual([])
  })

  it('still passes the postbuild check', () => {
    expect(checkOut(OUT)).toEqual([])
  })
})

describe('built pages', () => {
  it('builds the three pages and the not-found page', () => {
    const names = pages.map((p) => p.name)
    for (const expected of ['404.html', 'about/index.html', 'index.html', 'method/index.html']) {
      expect(names).toContain(expected)
    }
  })

  it('puts the exact pilot sentence from results.json on every page', () => {
    expect(pilotNotice).toContain('Western Cape only, 406 wards in 6 districts')
    for (const page of pages) {
      expect(page.html, page.name).toContain(pilotNotice)
    }
  })

  it('says noindex and nofollow on every page', () => {
    for (const page of pages) {
      // The not-found pages get a plain noindex from Next as well as ours.
      const tags = [...page.html.matchAll(/<meta name="robots" content="([^"]*)"/g)].map((m) => m[1])
      expect(tags.length, page.name).toBeGreaterThan(0)
      expect(tags.join(' '), page.name).toMatch(/noindex/)
      expect(tags.join(' '), page.name).toMatch(/nofollow/)
    }
  })

  it('lets the SRTM DOI wrap so the about page does not scroll sideways on a phone', () => {
    const about = pages.find((p) => p.name === 'about/index.html')?.html ?? ''
    const doi = about.match(/<span class="([^"]*)">doi:10\.5067\/MEASURES\/SRTM\/SRTMGL1\.003<\/span>/)
    expect(doi, 'DOI is in its own span').not.toBeNull()
    expect(doi?.[1]).toContain('overflow-wrap:anywhere')
  })

  it('gives the author and a mailto contact on the about page, and drops the old sentence', () => {
    const about = pages.find((p) => p.name === 'about/index.html')?.html ?? ''
    expect(about).not.toContain('No contact address is published during the pilot.')
    expect(about).toContain('Ubayd Hattas')
    expect(about).toContain('Author and contact')
    const link = about.match(/<a [^>]*href="mailto:uhattas@gmail\.com"[^>]*>([^<]*)<\/a>/)
    expect(link, 'mailto link').not.toBeNull()
    expect(link?.[0]).toContain('aria-label="Email Ubayd Hattas at uhattas@gmail.com"')
    expect(link?.[0]).toContain('overflow-wrap:anywhere')
    expect(link?.[1]).toBe('uhattas@gmail.com')
  })

  it('shows the manifest "written" date in the footer of every page', () => {
    const manifest = JSON.parse(
      fs.readFileSync(path.join(WEB, 'fixtures', 'pilot-synthetic', 'manifest.json'), 'utf-8'),
    )
    for (const page of pages) {
      const footer = page.html.match(/<footer[\s\S]*?<\/footer>/)
      expect(footer?.[0], page.name).toContain(`Release written: ${manifest.written}`)
    }
  })

  it('makes the skip link and the three nav links reachable, with 44px tap targets', () => {
    for (const page of pages) {
      expect(page.html, page.name).toContain('href="#main"')
      expect(page.html, page.name).toContain('id="main"')
      const nav = page.html.match(/<nav aria-label="Main"[\s\S]*?<\/nav>/)?.[0] ?? ''
      expect(nav.match(/<a /g)?.length, page.name).toBe(3)
      expect(nav.match(/min-h-\[44px\]/g)?.length, page.name).toBe(3)
    }
  })

  it('makes every scrollable table region focusable and labelled', () => {
    const html = pages.find((p) => p.name === 'index.html')?.html ?? ''
    const regions = [...html.matchAll(/<div[^>]*role="region"[^>]*>/g)].map((m) => m[0])
    expect(regions).toHaveLength(4)
    for (const tag of regions) {
      expect(tag).toContain('tabindex="0"')
      expect(tag).toContain('aria-label=')
    }
  })

  it('has 2022 in every title', () => {
    for (const page of pages) {
      const title = page.html.match(/<title>([^<]*)<\/title>/)
      expect(title, page.name).not.toBeNull()
      expect(title?.[1], page.name).toContain('2022')
    }
  })

  it('has the disclaimer line in the header of every page', () => {
    for (const page of pages) {
      const header = page.html.match(/<header[\s\S]*?<\/header>/)
      expect(header?.[0], page.name).toContain('Independent model estimate, not an official statistic')
    }
  })

  it('serves a robots.txt that lets crawlers read the noindex tag (W5)', () => {
    // A blocked page cannot show its noindex tag, so crawling must stay allowed.
    const robots = fs.readFileSync(path.join(OUT, 'robots.txt'), 'utf-8')
    expect(robots).toMatch(/User-agent: \*/)
    expect(robots).not.toMatch(/^Disallow:\s*\/\S*/m)
  })
})

describe('response headers file (W5)', () => {
  it('copies vercel.json into out/ with the three header rules for all paths', () => {
    const config = JSON.parse(fs.readFileSync(path.join(OUT, 'vercel.json'), 'utf-8'))
    expect(config.headers).toHaveLength(1)
    expect(config.headers[0].source).toBe('/(.*)')
    const headers = Object.fromEntries(
      config.headers[0].headers.map((h: { key: string; value: string }) => [h.key, h.value]),
    )
    expect(headers).toEqual({
      'X-Robots-Tag': 'noindex, nofollow',
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'strict-origin-when-cross-origin',
    })
  })
})

describe('results page, from the synthetic fixture', () => {
  const results = () => pages.find((p) => p.name === 'index.html')?.html ?? ''

  it('says the data is synthetic', () => {
    expect(results()).toContain('Synthetic test data')
  })

  it('has captioned tables and charts with a text alternative', () => {
    const html = results()
    expect(html.match(/<caption/g)?.length).toBe(4)
    expect(html.match(/<svg[^>]*role="img"/g)?.length).toBe(2)
    expect(html.match(/<desc /g)?.length).toBe(2)
    expect(html).toContain('scope="col"')
  })

  it('draws chart text at 12px or more when the chart is 360px wide', () => {
    const html = results()
    expect(html).toContain('viewBox="0 0 360 ')
    const sizes = [...html.matchAll(/<text[^>]*font-size="(\d+(?:\.\d+)?)"/g)].map((m) => Number(m[1]))
    expect(sizes.length).toBeGreaterThan(10)
    expect(Math.min(...sizes)).toBeGreaterThanOrEqual(12)
  })

  it('links the site name to the home page and drops the percentages note', () => {
    const html = results()
    expect(html).toMatch(/<a [^>]*href="\/"[^>]*>Ward population, 2022: a Western Cape pilot<\/a>/)
    expect(html).not.toContain('Percentages are fractions')
  })

  it('says the Cape Town figure is the lowest of the six districts', () => {
    expect(results()).toContain('the lowest of the six districts')
  })

  it('states plainly whether coverage met the target, from the data', () => {
    const html = results()
    expect(html).toContain('Coverage over all 400 wards is 83.0%')
    expect(html).toContain('missed the 88 to 92% target')
  })

  it('shows the six-district caveat and the Cape Town section', () => {
    const html = results()
    expect(html).toContain('With 6 districts these coverage figures are rough')
    expect(html).toContain('share 4 of their 5 calibration districts')
    expect(html).toContain('Where the intervals fall short: Cape Town')
  })

  it('shows an interval factor with every coverage row', () => {
    expect(results()).toContain('0.50 to 2.01')
  })

  it('shows the municipal summary with its caveats and names no municipality (W11)', () => {
    const html = results()
    const statement = html.match(/<p[^>]*data-municipal-statement[^>]*>([\s\S]*?)<\/p>/)?.[1]
    expect(statement).toContain('inside the interval for 18 of 21 municipalities (85.7%)')
    expect(statement).toContain('The median interval is 350% of the estimate wide')
    for (const sentence of [
      'measured in held-out districts, not guaranteed. There is no target for it',
      'With 21 municipalities these counts are rough',
      'one municipality moves coverage by about 5 points',
      'Results are given for the whole province only. No district or municipality is listed.',
      'The interval covers model error only',
      'two methods disagree. It does not show which is closer',
    ]) {
      expect(html).toContain(sentence)
    }
    expect(html).not.toContain('Districts with fewer than')
    // One row for the whole province: no district or place label in the municipal table.
    const table = html.match(/Municipal totals inside the 90% interval, whole Western Cape[\s\S]*?<\/table>/)?.[0] ?? ''
    expect(table).not.toBe('')
    expect(table.match(/<tr/g)?.length).toBe(2) // header row and one data row
    for (const label of ['CPT', 'BB1', 'BB5', 'Cape Town', 'scope="row"']) {
      expect(table).not.toContain(label)
    }
    expect(table).toMatch(/<td[^>]*>21<\/td>/)
    // No municipality code (WC0xx and the like), name or ward code reaches the page.
    expect(html).not.toMatch(/WC0\d\d/)
    expect(html).not.toMatch(/Local Municipality/)
    expect(html).not.toMatch(/(?<![\d.])\d{8}(?![\d.])/)
  })
})

describe('the out folder holds nothing private', () => {
  // The same check `npm run build` runs as its postbuild step (scripts/check-out.mjs): no
  // private path, no ward_estimates, no ward, geometry or coordinates key, exactly two data files.
  it('passes the postbuild check', () => {
    expect(checkOut(OUT)).toEqual([])
  })
})
