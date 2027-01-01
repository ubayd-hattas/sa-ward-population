import Link from 'next/link'
import { count, percent } from '@/lib/format'
import { INTERVAL_NOTE } from '@/lib/figures'
import { PROVINCES } from '@/lib/provinces'
import { interval90, type SiteManifest } from '@/lib/site'
import type { Ward } from '@/lib/wards'

export function OverviewView({ manifest, wards }: { manifest: SiteManifest; wards: Ward[] }) {
  const row = interval90(manifest)
  const summary = manifest.metrics.municipal_summary

  const byProvince = PROVINCES.map((province) => {
    const inProvince = wards.filter((w) => w.province === province.code)
    return {
      ...province,
      wards: inProvince.length,
      municipalities: new Set(inProvince.map((w) => w.municipalityCode)).size,
    }
  })

  return (
    <div className="prose-page">
      <h1 className="font-display text-h1">
        Ward population in 2022: independent model estimates for South Africa
      </h1>
      <p className="mt-4 text-lede">
        A model estimates how many people lived in each of South Africa&rsquo;s {count(wards.length)}{' '}
        wards in 2022, from satellite-derived data on buildings and land. Every estimate comes
        with a 90% interval and sits beside Stats SA&rsquo;s own ward-level estimate. It is for
        readers who want a model-based estimate to read alongside the official figures. The model
        is trained on Stats SA&rsquo;s 2022 ward figures, most of them adjusted Census 2022
        figures, so it is not a separate count. No census figure is used as an input.
      </p>
      <p>
        This is a student project. It is not an official statistic, not a Stats SA product and
        not a current population figure. Where the two sets of numbers differ, two methods
        disagree. That does not show which is closer, and it is not evidence that people were
        missed or counted twice.
      </p>

      <h2>Start here</h2>
      <ul>
        <li>
          <Link href="/map/" className="link">Open the ward map</Link>, coloured by
          estimated people per km² or by the difference from Stats SA&rsquo;s figure.
        </li>
        <li>
          <Link href="/wards/" className="link">Find a ward</Link> by ward code or municipality
          name.
        </li>
        <li>
          <Link href="/municipalities/" className="link">See the municipalities</Link>, each
          estimate with its interval and Stats SA&rsquo;s figure.
        </li>
        <li>
          <Link href="/downloads/" className="link">Download the release files</Link>, with the
          same estimates and intervals.
        </li>
        <li>
          <Link href="/method/" className="link">Read the method and limits</Link>, including how
          wide the intervals are.
        </li>
      </ul>

      <h2>How far to trust an interval</h2>
      <p data-coverage-statement>
        Over all {count(row.wards)} wards, Stats SA&rsquo;s ward-level estimate fell inside the
        model&rsquo;s 90% interval for {percent(row.coverage)} of them. That was measured on
        wards the model had not seen, not guaranteed for any one ward. The median interval is{' '}
        {percent(row.median_width_pct, 0)} of the estimate wide, so a single ward&rsquo;s range is
        often broad. {INTERVAL_NOTE}
      </p>
      {summary ? (
        <p data-municipal-summary>
          For municipalities, Stats SA&rsquo;s figure fell inside the 90% interval for{' '}
          {count(summary.inside)} of {count(summary.municipalities)} ({percent(summary.coverage)}).
        </p>
      ) : (
        <p data-municipal-withheld role="status">
          Municipal figures are withheld in this release. The ward figures are published.
        </p>
      )}

      <h2>All nine provinces</h2>
      <div
        tabIndex={0}
        role="region"
        aria-label="Wards and municipalities by province (scrollable)"
        className="my-4 overflow-x-auto rounded border border-rule"
      >
        <table className="w-full min-w-[22rem] border-collapse text-left text-small">
          <caption className="bg-subtle px-3 py-2 text-left font-semibold">
            Wards and municipalities in this release, by province
          </caption>
          <thead>
            <tr>
              <th scope="col" className="border-t border-rule px-3 py-2 font-semibold">Province</th>
              <th scope="col" className="border-t border-rule px-3 py-2 font-semibold">Wards</th>
              <th scope="col" className="border-t border-rule px-3 py-2 font-semibold">Municipalities</th>
            </tr>
          </thead>
          <tbody>
            {byProvince.map((p) => (
              <tr key={p.code}>
                <th scope="row" className="border-t border-rule px-3 py-2 font-semibold">{p.name}</th>
                <td className="border-t border-rule px-3 py-2 tabular-nums">{count(p.wards)}</td>
                <td className="border-t border-rule px-3 py-2 tabular-nums">{count(p.municipalities)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        Wards are the 2020 wards. The 2026 elections use different ones, and these estimates do
        not carry over to them.
        {process.env.NEW_WARDS === '1' && (
          <>
            {' '}The <Link href="/new-wards/" className="link">2026 wards</Link> page has separate
            2022 figures for the new boundaries.
          </>
        )}
      </p>
    </div>
  )
}
