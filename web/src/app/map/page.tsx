import type { Metadata } from 'next'
import { WardMap } from '@/components/WardMap'
import { count } from '@/lib/format'
import { loadWards } from '@/lib/site'

export const metadata: Metadata = {
  title: 'Ward map: 2022 population model estimates, South Africa',
}

export default function MapPage() {
  const total = loadWards().length
  return (
    <div>
      <h1 className="font-display text-h1">Ward map, 2022</h1>
      <p className="mt-4 text-lede">
        Model estimates of 2022 population for {count(total)} wards, on the 2020 boundaries. Choose
        a ward on the map, or search for it, to see its estimate with a 90% interval and Stats
        SA&rsquo;s ward-level estimate beside it.
      </p>
      <div className="mt-6">
        <WardMap />
      </div>
      <noscript>
        <p className="mt-6 rounded border border-rule bg-subtle px-4 py-3 text-small">
          The map needs JavaScript. The same figures are in the files on the downloads page.
        </p>
      </noscript>
    </div>
  )
}
