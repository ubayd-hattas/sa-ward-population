// Builds the private map from the synthetic fixture and checks it (decisions L2, L4, W12, P11).
// The normal build is checked in site.test.ts. Here: the private build lands in out-private/,
// never touches out/, and carries the banner and the W7 header.
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { beforeAll, describe, expect, it } from 'vitest'

const WEB = path.join(__dirname, '..')
const OUT_PRIVATE = path.join(WEB, 'out-private')
const OUT = path.join(WEB, 'out')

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
}

let outBefore: string | null = null
let html = ''
let files: string[] = []
let scripts = ''

beforeAll(() => {
  // A leftover out/ from another test must come out of this run exactly as it went in.
  outBefore = fs.existsSync(OUT) ? JSON.stringify(walk(OUT).sort()) : null
  fs.rmSync(OUT_PRIVATE, { recursive: true, force: true })
  const env = { ...process.env, PILOT_USE_FIXTURE: '1' }
  execFileSync(process.execPath, ['scripts/build-private-map.mjs'], { cwd: WEB, env, stdio: 'pipe' })
  files = walk(OUT_PRIVATE).map((f) => path.relative(OUT_PRIVATE, f).replaceAll('\\', '/'))
  html = decodeHtml(fs.readFileSync(path.join(OUT_PRIVATE, 'map', 'index.html'), 'utf-8'))
  scripts = walk(OUT_PRIVATE)
    .filter((f) => /\.(js|mjs)$/.test(f))
    .map((f) => fs.readFileSync(f, 'utf-8'))
    .join('\n')
}, 300_000)

describe('the private build', () => {
  it('has a /map route, one outline file per province and the residuals, in out-private/', () => {
    expect(files).toContain('map/index.html')
    for (const code of ['WC', 'EC', 'NC', 'FS', 'KZN', 'NW', 'GT', 'MP', 'LIM']) {
      expect(files).toContain(`private-map/outlines/${code}.geojson`)
    }
    expect(files).toContain('private-map/outlines/index.json')
    expect(files).toContain('private-map/ward_residuals.json')
    expect(files).toContain('map-worker/maplibre-gl-worker.mjs')
    expect(files).toContain('data/wards.json')
  })

  it('does not write to out/', () => {
    const after = fs.existsSync(OUT) ? JSON.stringify(walk(OUT).sort()) : null
    expect(after).toBe(outBefore)
    if (after !== null) expect(after).not.toMatch(/geojson|maplibre/i)
  })

  it('shows the private banner and the W7 header, and no pilot sentence', () => {
    expect(html).toContain('Private view: contains MDB ward geometry, do not publish or share')
    expect(html).not.toMatch(/Pilot: Western Cape only/)
    expect(html).toContain('Independent model estimate, not an official statistic')
    expect(html).toContain('2022')
  })

  it('is not indexed', () => {
    expect(html).toMatch(/<meta name="robots" content="[^"]*noindex/)
  })

  it('loads no script, style or font from another host', () => {
    const external = [...html.matchAll(/(?:src|href)="(https?:\/\/[^"]+)"/g)].map((m) => m[1])
    expect(external).toEqual([])
  })

  it('writes the geometry only under out-private/private-map/outlines/, nine files', () => {
    const geometry = files.filter((f) => /\.geojson$/i.test(f))
    expect(geometry).toHaveLength(9)
    expect(geometry.every((f) => f.startsWith('private-map/outlines/'))).toBe(true)
  })

  it('carries the provisional MDB credit in the map code', () => {
    expect(scripts).toContain('Ward boundaries: Municipal Demarcation Board')
  })

  it('does not link to /map from any other page', () => {
    const pages = files.filter((f) => f.endsWith('.html') && f !== 'map/index.html')
    for (const page of pages) {
      const text = fs.readFileSync(path.join(OUT_PRIVATE, page), 'utf-8')
      expect(text, page).not.toMatch(/href="\/map\/?"/)
    }
  })
})
