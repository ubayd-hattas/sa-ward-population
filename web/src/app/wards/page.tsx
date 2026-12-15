import type { Metadata } from 'next'
import { WardLookup } from '@/components/WardLookup'
import { count } from '@/lib/format'
import { loadWards } from '@/lib/site'

export const metadata: Metadata = {
  title: 'Find a ward: 2022 ward population model estimates, South Africa',
}

export default function WardsPage() {
  const total = loadWards().length
  return (
    <div className="prose-page">
      <h1 className="font-display text-h1">Find a ward</h1>
      <p className="mt-4 text-lede">
        Every ward shows the model estimate for 2022 with its 90% interval, and Stats SA&rsquo;s
        ward-level estimate beside it, labelled. All {count(total)} wards on the 2020 boundaries are here, in nine
        provinces.
      </p>
      <div className="mt-6">
        <WardLookup />
      </div>
      <noscript>
        <p className="mt-6 rounded border border-rule bg-subtle px-4 py-3 text-small">
          The ward lookup needs JavaScript. The same figures are in the files on the downloads
          page.
        </p>
      </noscript>
    </div>
  )
}
