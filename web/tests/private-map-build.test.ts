// Builds the private log error view from the synthetic fixtures and checks it (decisions P11, P25).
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

beforeAll(() => {
  // A leftover out/ from another test must come out of this run exactly as it went in.
  outBefore = fs.existsSync(OUT) ? JSON.stringify(walk(OUT).sort()) : null
  fs.rmSync(OUT_PRIVATE, { recursive: true, force: true })
  const env = { ...process.env, PILOT_USE_FIXTURE: '1' }
  execFileSync(process.execPath, ['scripts/build-private-map.mjs'], { cwd: WEB, env, stdio: 'pipe' })
  files = walk(OUT_PRIVATE).map((f) => path.relative(OUT_PRIVATE, f).replaceAll('\\', '/'))
  html = decodeHtml(fs.readFileSync(path.join(OUT_PRIVATE, 'residual-map', 'index.html'), 'utf-8'))
}, 300_000)

describe('the private build', () => {
  it('has the public map, the residual route and the residuals, in out-private/', () => {
    for (const file of [
      'map/index.html',
      'residual-map/index.html',
      'private-map/ward_residuals.json',
      'outlines/WC.geojson',
      'map-worker/maplibre-gl-worker.mjs',
      'data/wards.json',
    ]) {
      expect(files).toContain(file)
    }
  })

  it('does not write to out/', () => {
    const after = fs.existsSync(OUT) ? JSON.stringify(walk(OUT).sort()) : null
    expect(after).toBe(outBefore)
    if (after !== null) expect(after).not.toMatch(/residual/i)
  })

  it('shows the private banner and the W7 header, and no pilot sentence', () => {
    expect(html).toContain('Private view: per-ward log errors, do not publish or share')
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

  it('is not linked from any other page', () => {
    for (const page of files.filter((f) => f.endsWith('.html') && !f.startsWith('residual-map/'))) {
      expect(fs.readFileSync(path.join(OUT_PRIVATE, page), 'utf-8'), page).not.toMatch(/residual-map/)
    }
  })
})
