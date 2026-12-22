// The private log error route. Next treats this file as a page only when the private build
// lists the `private.tsx` extension (see next.config.mjs). In a normal build it is ignored,
// and so is everything only it imports (decision P25).
import type { Metadata } from 'next'
import { ResidualMap } from '@/components/ResidualMap'

export const metadata: Metadata = {
  title: 'Private log error map, 2022 model estimates, South Africa',
  robots: { index: false, follow: false },
}

export default function ResidualMapPage() {
  return (
    <div>
      <h1 className="mb-4 font-display text-h1">Private log error map: 2022 model estimates</h1>
      <ResidualMap />
    </div>
  )
}
