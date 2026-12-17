import type { Metadata } from 'next'
import Link from 'next/link'
import type { ReactNode } from 'react'
import { SiteNav } from '@/components/SiteNav'
import { HEADER_LINE } from '@/lib/figures'
import { isSynthetic, loadManifest } from '@/lib/site'
import './globals.css'

// The site is public but not indexed until launch. robots.txt (public/) does not block
// crawling, so crawlers can read the noindex tag; public/vercel.json adds the same rule as an
// X-Robots-Tag header (decisions W5, P10).
export const metadata: Metadata = {
  title: '2022 ward population model estimates, South Africa',
  description:
    'Independent model estimates of 2022 population for South African wards, each with a 90% interval. Not an official statistic.',
  robots: { index: false, follow: false },
}

export default function RootLayout({ children }: { children: ReactNode }) {
  const manifest = loadManifest()
  return (
    <html lang="en-ZA">
      <body>
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-ink focus:px-4 focus:py-2 focus:text-paper focus:outline-paper"
        >
          Skip to the content
        </a>
        <header className="border-b border-rule">
          {/* Decision W7: this line is in the header of every page. */}
          <p className="bg-ink px-4 py-2 text-center text-small font-semibold text-paper">
            {HEADER_LINE}
          </p>
          <div className="container-page py-4">
            <p className="font-display text-h3">
              <Link href="/" className="hover:underline">
                Ward population, 2022: model estimates for South Africa
              </Link>
            </p>
            <SiteNav />
          </div>
        </header>
        <main id="main" className="container-page py-8">
          {isSynthetic(manifest) && (
            <p
              role="note"
              className="mb-6 rounded border-2 border-bad px-4 py-3 text-small font-semibold text-bad"
            >
              Synthetic test data. Every number on this page is invented. This is a build for
              testing, not a release.
            </p>
          )}
          {children}
        </main>
        <footer className="border-t border-rule">
          <div className="container-page py-6 text-small text-muted">
            <p>{manifest.disclaimer}</p>
            <p>
              Release {manifest.release_version}. Figures describe 2022 and are not current
              population figures.
            </p>
            <p>Release written: {manifest.written}</p>
          </div>
        </footer>
      </body>
    </html>
  )
}
