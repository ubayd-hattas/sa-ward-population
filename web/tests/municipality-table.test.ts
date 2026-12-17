import { renderToStaticMarkup } from 'react-dom/server'
import { createElement } from 'react'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import { MunicipalityTable } from '@/components/MunicipalityTable'

const rows = [
  { code: 'BUF', name: 'Buffalo City', estimate: 873229, low: 618506, high: 1232854, reference: 975255 },
  { code: 'CPT', name: 'City of Cape Town', estimate: 4634578, low: 3315425, high: 6478599, reference: 4772846 },
]

describe('MunicipalityTable accessibility (T5.5)', () => {
  const html = renderToStaticMarkup(createElement(MunicipalityTable, { rows }))

  it('names the table with text outside the scrolling region, not a caption inside it', () => {
    // A caption inside the scroll box is as wide as the table and is cut off at 375 px.
    expect(html).not.toContain('<caption')
    const id = /<table aria-labelledby="([^"]+)"/.exec(html)?.[1]
    expect(id).toBeTruthy()
    const captionAt = html.indexOf(`id="${id}"`)
    const regionAt = html.indexOf('role="region"')
    expect(captionAt).toBeGreaterThan(-1)
    expect(captionAt).toBeLessThan(regionAt)
  })

  it('keeps the scrollable region focusable and labelled', () => {
    expect(html).toMatch(/<div tabindex="0" role="region" aria-label="[^"]+scrollable[^"]*"/)
  })

  it('draws the unpressed sort button border in a colour that reaches 3:1 on the page', () => {
    // --rule is 1.24:1 on --paper. --muted is 6.8:1.
    expect(html).toContain('border-muted')
    expect(html).not.toMatch(/<button[^>]*border-rule/)
  })

  it('has labelled filter, pressed-state sort buttons and column and row headers', () => {
    expect(html).toContain('Filter by name or code')
    expect(html).toContain('aria-pressed="true"')
    expect(html).toContain('scope="col"')
    expect(html).toContain('scope="row"')
  })
})

describe('skip link focus ring (T5.5)', () => {
  it('draws its focus ring in a colour that shows on the dark banner', () => {
    const layout = readFileSync(path.join(import.meta.dirname, '..', 'src', 'app', 'layout.tsx'), 'utf8')
    expect(layout).toContain('focus:outline-paper')
  })
})
