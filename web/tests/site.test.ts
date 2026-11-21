// Builds the site from the synthetic fixture, then checks every built page and the whole out/
// folder (decisions W4, W5, W7, L2, O2, P7).
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { beforeAll, describe, expect, it } from 'vitest'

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

  it('serves a robots.txt that disallows everything', () => {
    const robots = fs.readFileSync(path.join(OUT, 'robots.txt'), 'utf-8')
    expect(robots).toMatch(/User-agent: \*/)
    expect(robots).toMatch(/Disallow: \/\s*$/m)
  })
})

describe('results page, from the synthetic fixture', () => {
  const results = () => pages.find((p) => p.name === 'index.html')?.html ?? ''

  it('says the data is synthetic', () => {
    expect(results()).toContain('Synthetic test data')
  })

  it('has captioned tables and charts with a text alternative', () => {
    const html = results()
    expect(html.match(/<caption/g)?.length).toBe(3)
    expect(html.match(/<svg[^>]*role="img"/g)?.length).toBe(2)
    expect(html.match(/<desc /g)?.length).toBe(2)
    expect(html).toContain('scope="col"')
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
    expect(html).toContain('Why Cape Town is the weak district')
  })

  it('shows an interval factor with every coverage row', () => {
    expect(results()).toContain('0.50 to 2.01')
  })
})

describe('the out folder holds nothing private', () => {
  it('has no file called ward_estimates and no private path', () => {
    for (const file of allFiles) {
      const relative = path.relative(OUT, file).replaceAll('\\', '/')
      expect(relative).not.toMatch(/ward_estimates/i)
      expect(relative.split('/').map((p) => p.toLowerCase())).not.toContain('private')
    }
  })

  it('has no geometry or coordinates key and no ward code key in any text file', () => {
    const textual = /\.(html|json|txt|js|css|map)$/
    for (const file of allFiles.filter((f) => textual.test(f))) {
      const text = fs.readFileSync(file, 'utf-8')
      const relative = path.relative(OUT, file)
      expect(text, relative).not.toMatch(/"(geometry|coordinates|ward_code)"\s*:/)
      expect(text, relative).not.toMatch(/ward_estimates/)
    }
  })

  it('copies exactly two data files', () => {
    const data = allFiles
      .map((f) => path.relative(OUT, f).replaceAll('\\', '/'))
      .filter((f) => f.startsWith('data/'))
      .sort()
    expect(data).toEqual(['data/manifest.json', 'data/results.json'])
  })
})
