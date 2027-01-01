// A route only when NEW_WARDS=1: next.config.mjs lists the "newwards.tsx" extension then.
import fs from 'node:fs'
import path from 'node:path'
import type { Metadata } from 'next'
import Link from 'next/link'
import { Suspense } from 'react'
import { NewWardLookup } from '@/components/NewWardLookup'
import { NEW_WARDS_URL } from '@/lib/newWards'
import './print.css'

export const metadata: Metadata = {
  title: '2022 population figures on the 2026 wards, South Africa',
  description:
    "Stats SA's 2022 ward figures carried to South Africa's 2026 wards, with a range where a ward was split. Not an official statistic.",
  // The chosen ward is in the query string. Send other requests the site's address only.
  referrer: 'origin',
}

const FILES = [
  { name: 'README.txt', what: 'what the figures are, how far to trust them, and the credits' },
  { name: 'new_wards_2022.csv', what: 'one row per 2026 ward, in ward-code order' },
  { name: 'new_wards_sources.csv', what: 'the 2020 wards that feed each 2026 ward' },
]

function loadVersion(): { version: string; written: string } {
  const file = path.join(process.cwd(), 'public', NEW_WARDS_URL)
  const { version, created_utc: created } = JSON.parse(fs.readFileSync(file, 'utf-8'))
  return { version, written: String(created).slice(0, 10) }
}

export default function NewWardsPage() {
  const { version, written } = loadVersion()
  return (
    <div className="prose-page nw-page">
      <h1 className="font-display text-h1">2022 figures for the 2026 wards</h1>
      <p className="nw-screen-only mt-4 text-lede">
        Choose a 2026 ward to see Stats SA&rsquo;s 2022 figure, carried to that ward, and the
        project&rsquo;s model estimate for it.
      </p>
      <div className="mt-4">
        <Suspense fallback={<p>Loading the ward list.</p>}>
          <NewWardLookup />
        </Suspense>
      </div>
      <noscript>
        <p className="mt-6 rounded border border-rule bg-subtle px-4 py-3 text-small">
          The ward lookup needs JavaScript. The same figures are in the download files below.
        </p>
      </noscript>
      <div className="nw-screen-only">
        <h2>How this was made</h2>
        <p>
          The <Link href="/method/#new-wards" className="link">method page</Link> says how both
          figures were made and tested, and what was not tested.
        </p>
        <h2>Download the files</h2>
        <p>
          Version {version}, written {written}. These files are separate from the release named at
          the foot of this page. The carried figures stay under Stats SA&rsquo;s terms, and the{' '}
          <Link href="/about/" className="link">about page</Link> gives the licences.
        </p>
        <ul>
          {FILES.map((file) => (
            <li key={file.name}>
              <a
                className="link [overflow-wrap:anywhere]"
                href={`/data/new-wards/${file.name}`}
                download
              >
                {file.name}
              </a>
              : {file.what}.
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
