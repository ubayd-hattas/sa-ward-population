import Link from 'next/link'
import { MunicipalityTable } from '@/components/MunicipalityTable'
import { count, percent } from '@/lib/format'
import { INTERVAL_NOTE } from '@/lib/figures'
import type { SiteManifest } from '@/lib/site'
import type { MunicipalityRow } from '@/lib/municipalities'

export function MunicipalitiesView({
  manifest,
  rows,
}: {
  manifest: SiteManifest
  /** Null when the release withholds the municipal files (decision W17). */
  rows: MunicipalityRow[] | null
}) {
  const summary = manifest.metrics.municipal_summary

  return (
    <div className="prose-page">
      <h1 className="font-display text-h1">Municipalities</h1>
      {rows === null ? (
        <section aria-labelledby="withheld-heading" data-municipal-withheld>
          <h2 id="withheld-heading">Municipal figures are withheld in this release</h2>
          <p role="status">
            This release does not publish municipal estimates. The ward figures are published and
            are on the{' '}
            <Link href="/wards/" className="link">find a ward</Link> page. The release manifest on
            the{' '}
            <Link href="/downloads/" className="link">downloads page</Link> records that the
            municipal files are withheld.
          </p>
        </section>
      ) : (
        <>
          <p className="mt-4 text-lede">
            Each municipality has a model estimate for 2022 with its 90% interval, shown beside
            Stats SA&rsquo;s figure for the same municipality. The two are separate columns. A
            difference shows that two methods disagree. It does not show which is closer.
          </p>
          <ul>
            <li>
              The municipal interval is made for whole municipalities. The ward interval ends do
              not add up to a municipal interval.
            </li>
            <li>{INTERVAL_NOTE}</li>
            <li>
              Stats SA&rsquo;s figure is its Ward Level Small Area Population Estimates 2022,
              added up to the municipality. The table is not ranked: sort it by code or by name.
            </li>
            <li>
              The model estimates are not scaled to any official total, so adding them up does not
              give Stats SA&rsquo;s provincial or national figure.
            </li>
          </ul>
          {summary && (
            <p data-municipal-summary>
              Across all {count(summary.municipalities)} municipalities, Stats SA&rsquo;s figure
              falls inside the model&rsquo;s 90% interval for {count(summary.inside)} (
              {percent(summary.coverage)}). The median interval is {percent(summary.median_width_pct, 0)}{' '}
              of the estimate wide. This was measured in held-out districts, not guaranteed.
              For the other {count(summary.municipalities - summary.inside)}, Stats SA&rsquo;s
              figure falls outside the interval. That is still a disagreement between two methods,
              and it does not show which is closer.
            </p>
          )}
          <div className="mt-6">
            <MunicipalityTable rows={rows} />
          </div>
        </>
      )}
    </div>
  )
}
