import Link from 'next/link'
import { count } from '@/lib/format'
import { INTERVAL_NOTE } from '@/lib/figures'
import { provinceName } from '@/lib/provinces'
import { differenceSentence, type Ward } from '@/lib/wards'

/**
 * One ward. Every ward gets the same card, the same words and the same styling: no colour,
 * badge or marker depends on the size of the difference or on the ward's type (decision W3).
 */
export function WardCard({ ward }: { ward: Ward }) {
  return (
    <article aria-labelledby="ward-heading" className="rounded border border-rule p-4 sm:p-6">
      <h2 id="ward-heading" tabIndex={-1} className="!mt-0 font-display text-h2 outline-none">
        Ward {ward.number}, {ward.municipalityName}
      </h2>
      <p className="text-small text-muted">
        Ward code {ward.id}. {provinceName(ward.province)}, district {ward.district}. 2020 ward
        boundaries.
      </p>

      <dl className="mt-4 grid gap-4 sm:grid-cols-2">
        <div className="rounded bg-brand-50 p-4">
          <dt className="text-small font-semibold">Model estimate, 2022</dt>
          <dd className="mt-1">
            <span className="block font-display text-h2 tabular-nums lining-nums">{count(ward.estimate)} people</span>
            <span className="block text-small tabular-nums">
              90% interval: {count(ward.low)} to {count(ward.high)}
            </span>
          </dd>
        </div>
        <div className="rounded bg-subtle p-4">
          <dt className="text-small font-semibold">
            Stats SA ward-level estimate, 2022 (reference figure)
          </dt>
          <dd className="mt-1">
            <span className="block font-display text-h2 tabular-nums lining-nums">
              {count(ward.reference)} people
            </span>
            <span className="block text-small">
              Source: Statistics South Africa, Ward Level Small Area Population Estimates 2022.
            </span>
          </dd>
        </div>
      </dl>

      <p className="mt-4">{differenceSentence(ward)}</p>
      <p className="mt-2 text-small">
        A difference shows that two methods disagree. It does not show which is closer. {INTERVAL_NOTE}
      </p>
      <p className="mt-2 text-small">
        Not for allocating funds or services, or for legal or electoral use. The 2026 elections use
        different wards, so a ward with the same number there may cover a different area.
      </p>
      <p className="mt-2 text-small">
        How the estimate is made and where it falls short:{' '}
        <Link href="/method/" className="link">
          method and limits
        </Link>
        .
      </p>
    </article>
  )
}
