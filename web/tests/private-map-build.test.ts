// Builds the private map from the synthetic fixture and checks it (decisions L2, L4, P11).
// The normal build is checked in site.test.ts. Here: the private build lands in out-private/,
// never touches out/, and carries the banner, the pilot sentence and the W7 header.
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
let pilotNotice = ''

beforeAll(() => {
  // A leftover out/ from another test must come out of this run exactly as it went in.
  outBefore = fs.existsSync(OUT) ? JSON.stringify(walk(OUT).sort()) : null
  fs.rmSync(OUT_PRIVATE, { recursive: true, force: true })
  const env = { ...process.env, PILOT_USE_FIXTURE: '1' }
  execFileSync(process.execPath, ['scripts/build-private-map.mjs'], { cwd: WEB, env, stdio: 'pipe' })
  files = walk(OUT_PRIVATE).map((f) => path.relative(OUT_PRIVATE, f).replaceAll('\\', '/'))
  html = decodeHtml(fs.readFileSync(path.join(OUT_PRIVATE, 'map', 'index.html'), 'utf-8'))
  const results = JSON.parse(
    fs.readFileSync(path.join(WEB, 'fixtures', 'pilot-synthetic', 'results.json'), 'utf-8'),
  )
  pilotNotice = results.pilot_notice
}, 300_000)

describe('the private build', () => {
  it('has a /map route and the two private files, in out-private/', () => {
    expect(files).toContain('map/index.html')
    expect(files).toContain('private-map/wards_wc_simplified.geojson')
    expect(files).toContain('private-map/ward_estimates.json')
    expect(files).toContain('private-map/ward_residuals.json')
    expect(files).toContain('map-worker/maplibre-gl-worker.mjs')
  })

  it('does not write to out/', () => {
    const after = fs.existsSync(OUT) ? JSON.stringify(walk(OUT).sort()) : null
    expect(after).toBe(outBefore)
    if (after !== null) expect(after).not.toMatch(/geojson|maplibre/i)
  })

  it('shows the private banner, the pilot sentence and the W7 header', () => {
    expect(html).toContain('Private view: contains MDB ward geometry, do not publish or share')
    expect(html).toContain(pilotNotice)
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

  it('writes the private data only under out-private/private-map/', () => {
    const geometry = files.filter((f) => /\.geojson$/i.test(f))
    expect(geometry).toEqual(['private-map/wards_wc_simplified.geojson'])
  })
})
