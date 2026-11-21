import type { Metadata } from 'next'
import Link from 'next/link'

export const metadata: Metadata = {
  title: 'Page not found: 2022 ward population model estimates, Western Cape pilot',
}

export default function NotFound() {
  return (
    <div className="prose-page">
      <h1 className="font-display text-h1">Page not found</h1>
      <p className="mt-4">
        There is no such page. Go to the{' '}
        <Link href="/" className="link">
          results
        </Link>
        .
      </p>
    </div>
  )
}
