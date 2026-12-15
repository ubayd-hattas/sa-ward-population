// The private ward map route. Next treats this file as a page only when the private build
// lists the `private.tsx` extension (see next.config.mjs). In a normal build it is ignored.
// The outlines it draws are the Western Cape pilot's, so the page carries the W4 sentence
// itself: the national layout has no pilot notice. G9 replaces this map.
import fs from 'node:fs'
import path from 'node:path'
import type { Metadata } from 'next'
import { PrivateMap } from '@/components/PrivateMap'
import { readW4Sentence } from '@/lib/results'

export const metadata: Metadata = {
  title: 'Private ward map, 2022 model estimates, Western Cape pilot',
  robots: { index: false, follow: false },
}

export default function PrivateMapPage() {
  const decisions = path.join(process.cwd(), '..', 'docs', 'decisions.md')
  const notice = readW4Sentence(fs.readFileSync(decisions, 'utf-8'))
  return (
    <div>
      <h1 className="mb-4 font-display text-h1">Private ward map: 2022 model estimates</h1>
      <p
        data-pilot-notice
        className="mb-4 rounded border border-rule bg-subtle px-4 py-3 text-small text-ink"
      >
        {notice}
      </p>
      <PrivateMap />
    </div>
  )
}
