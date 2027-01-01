// The 2026-ward flag (NEW_WARDS=1): the check that keeps every trace out when it is off, and one
// flagged build from the fixtures. The flag-off build is checked in site.test.ts.
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript module without type declarations
import { checkOut } from '../scripts/check-out-lib.mjs'

const WEB = path.join(__dirname, '..')
const OUT = path.join(WEB, 'out')
const NEXT_BIN = path.join(WEB, 'node_modules', 'next', 'dist', 'bin', 'next')
const read = (relative: string) => fs.readFileSync(path.join(OUT, relative), 'utf-8')

beforeAll(() => {
  const env = { ...process.env, PILOT_USE_FIXTURE: '1', NEW_WARDS: '1' }
  const run = (...args: string[]) =>
    execFileSync(process.execPath, args, { cwd: WEB, env, stdio: 'pipe' })
  fs.rmSync(OUT, { recursive: true, force: true })
  run('scripts/prepare-data.mjs')
  run(NEXT_BIN, 'build')
  run('scripts/flatten-segments.mjs')
  run('scripts/check-out.mjs')
}, 300_000)

// Leave nothing of the flagged build behind.
afterAll(() => {
  fs.rmSync(OUT, { recursive: true, force: true })
  fs.rmSync(path.join(WEB, 'public', 'data', 'new-wards'), { recursive: true, force: true })
})

describe('a build with NEW_WARDS=1', () => {
  it('has the page, the nav link and both download links', () => {
    const html = read('new-wards/index.html')
    expect(html).toContain('href="/data/new-wards/new_wards_2022.csv"')
    expect(html).toContain('href="/data/new-wards/new_wards_sources.csv"')
    expect(html).toContain('needs JavaScript')
    expect(html).toMatch(/<meta name="referrer" content="origin"/)
    expect(html).toContain('2022')
    expect(read('index.html')).toContain('href="/new-wards/"')
  })

  it('names the version of its files, which is not the release in the footer', () => {
    const written = JSON.parse(read('data/new-wards/new-wards.json')).created_utc.slice(0, 10)
    const html = read('new-wards/index.html').replaceAll('<!-- -->', '')
    expect(html).toMatch(new RegExp(`Version \\d+\\.\\d+\\.\\d+, written ${written}`))
  })

  it('is explained on the other pages', () => {
    expect(read('method/index.html')).toContain('id="new-wards"')
    expect(read('about/index.html')).toContain('LICENSE-NEW-WARDS.md')
    expect(read('downloads/index.html')).toContain('Files for the 2026 wards')
    expect(read('index.html')).toContain('separate')
  })

  it('passes its own check, and fails the check for a normal build', () => {
    expect(checkOut(OUT, { newWards: true })).toEqual([])
    const faults = checkOut(OUT).join('\n')
    for (const file of ['new-wards/index.html', 'index.html', 'data/new-wards/new-wards.json']) {
      expect(faults).toContain(file)
    }
  })
})

describe('the flag-off check', () => {
  const inFolder = (name: string, content: string, check: (dir: string) => void) => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'new-wards-out-'))
    try {
      const file = path.join(dir, name)
      fs.mkdirSync(path.dirname(file), { recursive: true })
      fs.writeFileSync(file, content)
      check(dir)
    } finally {
      fs.rmSync(dir, { recursive: true, force: true })
    }
  }

  it.each([
    ['page.html', '<a href="/new-wards/">2026 wards</a>'],
    ['chunk.js', 'var a="carried_2022"'],
    ['page.txt', 'Figures on the 2026 wards'],
    ['credits.html', 'Daniel de Kadt'],
    ['data/new-wards/new_wards_2022.csv', 'ward_id\n'],
  ])('finds a trace in %s', (name, content) => {
    inFolder(name, content, (dir) => {
      expect(checkOut(dir).join('\n')).toMatch(/2026-ward product/)
      expect(checkOut(dir, { newWards: true }).join('\n')).not.toMatch(/2026-ward product/)
    })
  })

  it('lets the existing sentence about the 2026 elections pass', () => {
    inFolder('a.html', 'The 2026 elections use different wards.', (dir) => {
      expect(checkOut(dir).join('\n')).not.toMatch(/2026-ward product/)
    })
  })
})
