// The private ward map route. Next treats this file as a page only when the private build
// lists the `private.tsx` extension (see next.config.mjs). In a normal build it is ignored.
import type { Metadata } from 'next'
import { PrivateMap } from '@/components/PrivateMap'

export const metadata: Metadata = {
  title: 'Private ward map, 2022 model estimates, Western Cape pilot',
  robots: { index: false, follow: false },
}

export default function PrivateMapPage() {
  return (
    <div>
      <h1 className="mb-4 font-display text-h1">Private ward map: 2022 model estimates</h1>
      <PrivateMap />
    </div>
  )
}
