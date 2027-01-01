import path from 'node:path'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { NewWardCard } from '../src/components/NewWardCard'
import { NewWardLookupView, type Load } from '../src/components/NewWardLookup'
import {
  hrefWithWard,
  municipalitiesByProvince,
  parseNewWards,
  shareText,
  wardFromSearch,
  wardsIn,
} from '../src/lib/newWards'
// @ts-expect-error plain JavaScript module without type declarations
import { buildNewWards } from '../scripts/new-wards-lib.mjs'

const FIXTURE = path.join(__dirname, '..', 'fixtures', 'new-wards-synthetic')
const data = parseNewWards(buildNewWards(FIXTURE, null).data)!

const decode = (html: string) =>
  html.replace(/<!-- -->/g, '').replace(/&#x27;/g, "'").replace(/&amp;/g, '&')
// Collapsing every run of white space also turns the thousands separator into a plain space.
const text = (html: string) => decode(html).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ')

const ward = (id: string) => data.wards.find((w) => w.id === id)!
const card = (id: string) =>
  text(renderToStaticMarkup(createElement(NewWardCard, { ward: ward(id), weakProvinces: { NC: 0.687 }, smallWards: data.smallWards })))

const RANGE = 'What the range means'
const VERY = 'The carried figure is very uncertain. This describes wards of this kind. It says nothing about this ward alone.'
const BESIDE = '2022 people on 2026 boundaries. Areas that have grown since will be too low.'
const BOTH =
  'The model was trained on Stats SA figures from other districts, so agreement between the two is not independent confirmation.'

describe('the wording of one ward', () => {
  it('keeps the order the contract gives', () => {
    const t = card('99901003')
    const order = [
      "Stats SA's 2022 figure, carried to the 2026 ward",
      'Range: 5 500 to 6 800 people.',
      RANGE,
      'The 2020 wards it came from',
      'Model estimate, 2022, on the 2026 ward',
      '90% interval: 4 700 to 8 900 people.',
      'Notes',
      'For planning services, read beside official figures. Not for deciding on their own how funds or services are allocated, and not for ward delimitation, election results or claims about a party.',
      'Credits',
      'https://ddekadt.com/elections/sa-2026/',
    ].map((part) => t.indexOf(part))
    expect(order.every((at) => at >= 0), String(order)).toBe(true)
    expect(order).toEqual([...order].sort((a, b) => a - b))
    expect(t).not.toMatch(/population of ward/i)
  })

  it('says an unchanged ward is Stats SA’s own figure, with no range', () => {
    const t = card('99901001')
    expect(t).toContain("This ward's boundary did not change. This is Stats SA's own 2022 figure.")
    expect(t).not.toContain('Range:')
    expect(t).not.toContain(RANGE)
  })

  it('says almost no splitting for a ward moved whole', () => {
    const t = card('99901002')
    expect(t).toContain('almost no splitting')
    expect(t).not.toContain('Range:')
  })

  it('gives no range for a figure of 0', () => {
    const t = card('99901005')
    expect(t).toContain('0 people')
    expect(t).toContain('No range is given for a figure of 0.')
    expect(t).not.toContain(RANGE)
  })

  it('marks a very uncertain ward in the given words, and no other', () => {
    expect(card('99901004')).toContain(VERY)
    expect(card('99901003')).not.toContain('very uncertain')
  })

  it('names a weak province wherever a range is shown', () => {
    const named = 'under 80% of wards fell inside the range in Northern Cape.'
    expect(card('99902001')).toContain(
      'In our test, 68 in 100 wards in Northern Cape fell inside this range. The target is 90, so the range is too narrow here.',
    )
    expect(card('99901003')).toContain(named)
    expect(card('99902002')).not.toContain('In our test')
  })

  it('says a difference does not show which figure is closer, only beside two figures', () => {
    const line = 'A difference shows that two methods disagree. It does not show which is closer.'
    expect(card('99901003')).toContain(line)
    expect(card('99902001')).not.toContain(line)
  })

  it('says a withheld estimate is withheld, not on its way', () => {
    const held = { ...ward('99902001'), modelNote: 'withheld' as const }
    const html = renderToStaticMarkup(createElement(NewWardCard, { ward: held, weakProvinces: {}, smallWards: null }))
    expect(text(html)).toContain('No model estimate: it did not pass the checks set for it.')
  })

  it('names the size of a small ward beside its range, outside the weak provinces', () => {
    const line =
      'In our test, 74 in 100 wards with a figure under 5 000 fell inside this range. The target is 90, so the range is too narrow here.'
    const small = (id: string, carried: number) =>
      text(
        renderToStaticMarkup(
          createElement(NewWardCard, {
            ward: { ...ward(id), carried },
            weakProvinces: { NC: 0.687 },
            smallWards: data.smallWards,
          }),
        ),
      )
    expect(small('99901003', 4999)).toContain(line)
    expect(small('99901003', 5000)).not.toContain(line)
    expect(small('99902001', 4300)).not.toContain(line)
    expect(small('99901001', 400)).not.toContain(line)
  })

  it('gives each model note in its own words', () => {
    expect(card('99901004')).toContain(
      'No model estimate: this ward spans areas the model was trained on.',
    )
    expect(card('99902001')).toContain('No model estimate yet.')
    expect(card('99902001')).not.toContain('90% interval')
  })

  it('puts the boundary sentence beside each figure, and the independence note beside two', () => {
    expect(card('99901003').split(BESIDE)).toHaveLength(3)
    expect(card('99902001').split(BESIDE)).toHaveLength(2)
    expect(card('99901003')).toContain(BOTH)
    expect(card('99902001')).not.toContain(BOTH)
  })

  it('lists the 2020 wards in code order with their share and people', () => {
    expect(card('99901003')).toMatch(/99801002 under 0\.1% 1 99801003 76\.[23]% 6 099/)
  })

  it('says so when no 2020 ward is listed', () => {
    expect(card('99901005')).toContain('No 2020 ward is listed')
  })

  it('writes a small share as under 0.1%', () => {
    expect([shareText(0.0002), shareText(0.001), shareText(1), shareText(0)]).toEqual([
      'under 0.1%', '0.1%', '100.0%', 'under 0.1%',
    ])
  })
})

describe('the address', () => {
  it('reads the ward from ?ward=', () => {
    expect(wardFromSearch('?ward=99901001')).toBe('99901001')
    expect(wardFromSearch('?a=1&ward=abc')).toBe('abc')
    expect(wardFromSearch('?ward=')).toBeNull()
    expect(wardFromSearch('')).toBeNull()
  })

  it('sets and removes the ward', () => {
    const base = 'https://example.test/new-wards/'
    expect(hrefWithWard(base, '99901001')).toBe(`${base}?ward=99901001`)
    expect(hrefWithWard(`${base}?ward=99901001#x`, '99902001')).toBe(`${base}?ward=99902001`)
    expect(hrefWithWard(`${base}?ward=99901001`, null)).toBe(base)
  })
})

describe('the pickers', () => {
  it('groups municipalities by province and lists wards by number', () => {
    expect(municipalitiesByProvince(data.wards)).toEqual([
      { province: 'WC', municipalities: [{ code: 'SYN1', name: 'Alpha (invented)' }] },
      { province: 'NC', municipalities: [{ code: 'SYN2', name: 'Beta (invented)' }] },
    ])
    expect(wardsIn(data.wards, 'SYN2').map((w) => w.number)).toEqual([1, 2, 3])
  })

  it('refuses a misshapen index', () => {
    expect(parseNewWards(null)).toBeNull()
    expect(parseNewWards({ version: 'x', weak_province_coverage: {}, rows: [[1]], sources: [] })).toBeNull()
  })
})

describe('the page states', () => {
  const nothing = () => {}
  const view = (load: Load, wardId: string | null = null, extra: object = {}) =>
    decode(
      renderToStaticMarkup(
        createElement(NewWardLookupView, {
          load,
          wardId,
          picked: '',
          copied: 'no',
          link: '',
          onMunicipality: nothing,
          onWard: nothing,
          onCopy: nothing,
          onRetry: nothing,
          ...extra,
        }),
      ),
    )
  const ready: Load = { state: 'ready', data }

  it('is loading, with both lists disabled and labelled', () => {
    const html = view({ state: 'loading' })
    expect(html).toContain('Loading the ward list.')
    expect(html).toMatch(/<label for="new-municipality"[^>]*>Municipality<\/label>/)
    expect(html).toMatch(/<label for="new-ward"[^>]*>Ward number<\/label>/)
    expect(html.match(/<select[^>]*disabled=""/g)).toHaveLength(2)
  })

  it('shows the error with a way to try again', () => {
    const html = view({ state: 'error', message: 'The server answered 404.' })
    expect(html).toContain('role="alert"')
    expect(html).toContain('The server answered 404.')
    expect(html).toContain('Try again')
  })

  it('shows no figure when nothing is chosen', () => {
    const html = view(ready)
    expect(html).toContain('Choose a municipality, then a ward number.')
    expect(html).not.toContain('<article')
    expect(html).not.toContain('Copy link')
  })

  it('offers the ward numbers of the picked municipality', () => {
    const html = view(ready, null, { picked: 'SYN2' })
    expect(html.match(/<option value="999020\d\d"/g)).toHaveLength(3)
  })

  it('opens the ward in the address, with its municipality selected', () => {
    const html = view(ready, '99902001')
    expect(html).toContain('<option value="SYN2" selected="">')
    expect(html).toContain('Beta (invented) (SYN2)')
    expect(html).toContain('Ward 1, Beta (invented)')
    expect(html).toContain('<option value="99902001" selected="">')
    expect(html).toContain('<article')
    expect(html).toContain('Copy link')
  })

  it('says when a code is unknown', () => {
    const html = view(ready, '12345678')
    expect(html).toContain('There is no 2026 ward with code 12345678.')
    expect(html).not.toContain('<article')
  })

  it('reports a copy that worked and one that failed', () => {
    expect(view(ready, '99901001', { copied: 'yes' })).toContain('Link copied.')
    expect(view(ready, '99901001', { copied: 'failed', link: 'https://x.test/?ward=1' })).toContain(
      'Copy it by hand: https://x.test/?ward=1',
    )
  })
})
