import type { Metadata } from 'next'
import Link from 'next/link'
import type { ReactNode } from 'react'
import { PilotNotice } from '@/components/PilotNotice'
import { SiteNav } from '@/components/SiteNav'
import { isSynthetic, loadManifest, loadResults } from '@/lib/results'
import './globals.css'

// Decision W5: the pilot site is public but not indexed. robots.txt (public/) does not block crawling, so crawlers can read the noindex tag. public/vercel.json (decision P10) adds the same rule as an X-Robots-Tag response header.
export const metadata: Metadata = {
  title: '2022 ward population model estimates, Western Cape pilot',
  description:
    'Independent model estimates of 2022 ward population for the Western Cape pilot. Not an official statistic.',
  robots: { index: false, follow: false },
}

// Decision W7: this line is in the header of every page.
const HEADER_LINE = 'Independent model estimate, not an official statistic'

export default function RootLayout({ children }: { children: ReactNode }) {
  const results = loadResults()
  const manifest = loadManifest()
  return (
    <html lang="en-ZA">
      <body>
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-ink focus:px-4 focus:py-2 focus:text-paper"
        >
          Skip to the content
        </a>
        <header className="border-b border-rule">
          <p className="bg-ink px-4 py-2 text-center text-small font-semibold text-paper">
            {HEADER_LINE}
          </p>
          <div className="container-page py-4">
            <p className="font-display text-h3">
              <Link href="/" className="hover:underline">
                Ward population, 2022: a Western Cape pilot
              </Link>
            </p>
            <SiteNav />
          </div>
        </header>
        <main id="main" className="container-page py-8">
          {isSynthetic(results) && (
            <p
              role="note"
              className="mb-6 rounded border-2 border-bad px-4 py-3 text-small font-semibold text-bad"
            >
              Synthetic test data. Every number on this page is invented. This is a build for
              testing, not a release.
            </p>
          )}
          <div className="mb-8">
            <PilotNotice text={results.pilot_notice} />
          </div>
          {children}
        </main>
        <footer className="border-t border-rule">
          <div className="container-page py-6 text-small text-muted">
            <p>{results.disclaimer}</p>
            <p>
              Release {results.model_version}. Figures describe 2022 and are not current
              population figures.
            </p>
            <p>Release written: {manifest.written}</p>
          </div>
        </footer>
      </body>
    </html>
  )
}
