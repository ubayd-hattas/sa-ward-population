import { readFileSync } from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'
import { ANALYTICS_SETUP } from '../src/lib/analytics'

type Event = { type: string; url: string }

describe('visitor statistics (decision W23)', () => {
  it('cuts the chosen ward off the address before a page view is sent', () => {
    const queue: IArguments[] = []
    const fakeWindow = { vaq: queue }
    new Function('window', ANALYTICS_SETUP)(fakeWindow)
    const [name, beforeSend] = Array.from(queue[0]!) as [string, (event: Event) => Event]
    expect(name).toBe('beforeSend')
    expect(beforeSend({ type: 'pageview', url: 'https://example.test/wards/#ward=30901028' })).toEqual({
      type: 'pageview',
      url: 'https://example.test/wards/',
    })
  })

  it.each([
    ['https://example.test/new-wards/?ward=30901028', 'https://example.test/new-wards/'],
    ['https://example.test/new-wards/?ward=30901028#top', 'https://example.test/new-wards/'],
    ['https://example.test/new-wards/?ward=1&utm_source=a&ward=2', 'https://example.test/new-wards/?utm_source=a'],
  ])('cuts the ward= parameter from %s', (sent, kept) => {
    const queue: IArguments[] = []
    new Function('window', ANALYTICS_SETUP)({ vaq: queue })
    const [, beforeSend] = Array.from(queue[0]!) as [string, (event: Event) => Event]
    expect(beforeSend({ type: 'pageview', url: sent }).url).toBe(kept)
  })

  it('sets the filter before the script, which waits for the page to be read', () => {
    const layout = readFileSync(path.join(import.meta.dirname, '..', 'src', 'app', 'layout.tsx'), 'utf8')
    expect(layout.indexOf('__html: ANALYTICS_SETUP')).toBeGreaterThan(-1)
    expect(layout).toContain('<script defer src={ANALYTICS_SCRIPT} />')
    expect(layout.indexOf('__html: ANALYTICS_SETUP')).toBeLessThan(layout.indexOf('<script defer src={ANALYTICS_SCRIPT} />'))
  })
})
