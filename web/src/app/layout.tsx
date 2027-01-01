import type { Metadata } from 'next'
import Link from 'next/link'
import type { ReactNode } from 'react'
import { SiteNav } from '@/components/SiteNav'
import { ANALYTICS_SCRIPT, ANALYTICS_SETUP } from '@/lib/analytics'
import { HEADER_LINE } from '@/lib/figures'
import { isSynthetic, loadManifest } from '@/lib/site'
import './globals.css'

// Search engines may index the site (decision P26 ended W5). Next adds its own noindex tag to the
// not-found pages.
export const metadata: Metadata = {
  title: '2022 ward population model estimates, South Africa',
  description:
    'Independent model estimates of 2022 population for South African wards, each with a 90% interval. Not an official statistic.',
  // Proves ownership to Google Search Console. It is public by design. Removing it ends the access.
  verification: { google: '4cQ9Aa-pr_GSQJhIg6v1WusBpalrMPjHhwhAnvcM0zU' },
}

// Read when the site is built, on the server only, so a normal build never holds these words.
const FLAGGED_LINKS =
  process.env.NEW_WARDS === '1' ? [{ href: '/new-wards/', label: '2026 wards' }] : []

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
            <SiteNav extra={FLAGGED_LINKS} />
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
        <script dangerouslySetInnerHTML={{ __html: ANALYTICS_SETUP }} />
        <script defer src={ANALYTICS_SCRIPT} />
      </body>
    </html>
  )
}
