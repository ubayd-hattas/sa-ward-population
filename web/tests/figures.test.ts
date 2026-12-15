// Every number the public copy quotes from docs/results.md is read back from that file here,
// so a changed result fails this test until src/lib/figures.ts is updated.
import fs from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import { FIGURES, INTERVAL_NOTE } from '../src/lib/figures'

const RESULTS = fs.readFileSync(path.join(__dirname, '..', '..', 'docs', 'results.md'), 'utf-8')

function block(name: string): string {
  const start = RESULTS.indexOf(`<!-- ${name}:start -->`)
  const end = RESULTS.indexOf(`<!-- ${name}:end -->`)
  expect(start, name).toBeGreaterThan(-1)
  expect(end, name).toBeGreaterThan(start)
  return RESULTS.slice(start, end)
}

const primary = block('national_intervals:district_5fold')
const lopo = block('national_intervals:province_lopo')
const municipal = block('national_municipal:district_5fold')

function pooledRow(text: string): string[] {
  const line = text.split('\n').find((l) => l.startsWith('| Types with fewer than 30 wards each, pooled'))
  expect(line).toBeDefined()
  return (line as string).split('|').map((c) => c.trim())
}

describe('figures.ts against docs/results.md (district_5fold block)', () => {
  it('has the width tail sentence with the same numbers', () => {
    const sentence = primary.match(/Width of the 90% intervals[^\n]*/)?.[0] ?? ''
    expect(sentence).toContain(`over all ${FIGURES.wards} wards: median ${FIGURES.medianWidthPercent}%`)
    expect(sentence).toContain(`wider than ${FIGURES.tail10Percent}% of the estimate`)
    expect(sentence).toContain(`wider than ${FIGURES.tail1Percent}%.`)
    expect(sentence).toContain(`${FIGURES.widestTimes} times as wide as its estimate`)
    expect(sentence).toContain('interpolated')
  })

  it('has the overall 90% coverage', () => {
    expect(primary).toContain(
      `Coverage of the 90% interval over all ${FIGURES.wards} wards is ${FIGURES.coverage90Percent}%`,
    )
  })

  it('has the pooled row: 33 wards, 63.6% coverage, 978% median width', () => {
    const cells = pooledRow(primary)
    expect(cells[2]).toBe(String(FIGURES.pooled.wards))
    expect(cells[5]).toContain(`${FIGURES.pooled.coveragePercent}%`)
    expect(cells[7]?.endsWith(`/ ${FIGURES.pooled.medianWidthPercent}%`)).toBe(true)
  })

  it('has the pooled leave-one-province-out coverage, and no other leave-one-province figure is used', () => {
    const cells = pooledRow(lopo)
    expect(cells[5]).toContain(`${FIGURES.pooled.coverageLeaveOneProvincePercent}%`)
    const quoted = [FIGURES.tail10Percent, FIGURES.tail1Percent, FIGURES.widestTimes]
    const lopoSentence = lopo.match(/Width of the 90% intervals[^\n]*/)?.[0] ?? ''
    for (const n of quoted) expect(lopoSentence).not.toContain(`${n}`)
  })

  it('has the pooled median difference in the settlement-type caveat', () => {
    expect(RESULTS).toContain(`(${FIGURES.pooled.medianDifferencePercent}% at the median)`)
  })

  it('has the Stats SA ward figure counts and the coverage target', () => {
    const s = FIGURES.statsSa
    const flat = RESULTS.replace(/\s+/g, ' ')
    expect(flat).toContain(`For ${s.pesAdjusted.toLocaleString('en-US')} wards the Stats SA figures are PES-adjusted Census 2022 figures`)
    expect(flat).toContain(`For ${s.raked} wards they are raked from the Census 2011 distribution, and ${s.unresolved} wards had an unresolved collection status`)
    expect(primary).toContain('inside the 88 to 92% target')
    expect(`${FIGURES.targetLow} to ${FIGURES.targetHigh}%`).toBe('88 to 92%')
  })

  it('has the interval note sentence', () => {
    expect(primary.replace(/\s+/g, ' ')).toContain(INTERVAL_NOTE)
  })
})

describe('the municipal summary in the manifest copy', () => {
  it('matches the national_municipal block (199 of 213, 93.4%, 68%)', () => {
    const row = municipal.split('\n').find((l) => /^\| 213 \|/.test(l)) ?? ''
    const cells = row.split('|').map((c) => c.trim())
    expect(cells.slice(1, 6)).toEqual(['213', '199', '10', '4', '68%'])
    expect(municipal).toContain('for 199 of 213 municipalities (93.4%)')
  })
})
