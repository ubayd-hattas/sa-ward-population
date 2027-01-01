import { INTERVAL_NOTE } from '@/lib/figures'
import { count } from '@/lib/format'
import {
  BESIDE_EVERY_FIGURE,
  CARRIED_LABEL,
  DIFFERENCE_NOTE,
  MODEL_LABEL,
  MODEL_NOTES,
  NOT_INDEPENDENT_NOTE,
  PRIOR_WORK_URL,
  RANGE_MEANING,
  SOURCE_NOTE,
  UNMEASURED_NOTE,
  USE_LINE,
  VERY_UNCERTAIN_NOTE,
  carriedLine,
  shareText,
  smallWardNote,
  weakProvinceNote,
  type NewWard,
  type SmallWards,
} from '@/lib/newWards'
import { provinceName } from '@/lib/provinces'

const SECTION = '!mb-2 !mt-5 font-display !text-h3'
const CELL = 'border-b border-rule py-1 pr-2'

/**
 * One 2026 ward. The order is fixed by the file contract: carried figure, what the range means,
 * the 2020 wards, the model estimate, notes, credits. Every ward looks the same (decision W3).
 */
export function NewWardCard({
  ward,
  weakProvinces,
  smallWards,
}: {
  ward: NewWard
  weakProvinces: Record<string, number>
  smallWards: SmallWards | null
}) {
  const weak = weakProvinceNote(weakProvinces, ward.province)
  const small = smallWardNote(smallWards, weakProvinces, ward)
  return (
    <article aria-labelledby="new-ward-heading" className="rounded border border-rule p-4 sm:p-6">
      <h2 id="new-ward-heading" className="!mt-0 font-display text-h2">
        Ward {ward.number}, {ward.municipalityName}
      </h2>
      <p className="text-small text-muted">
        Ward code {ward.id}. Municipal code {ward.municipality}. {provinceName(ward.province)}. 2026 ward boundaries.
      </p>

      <div className="rounded bg-subtle p-4">
        <h3 className="!m-0 !font-sans !text-small font-semibold">{CARRIED_LABEL}</h3>
        <p className="!mb-1 mt-1 font-display text-h2 tabular-nums lining-nums">
          {count(ward.carried)} people
        </p>
        <p className="!mb-2 text-small tabular-nums">{carriedLine(ward)}</p>
        <p className="!mb-0 text-small">{BESIDE_EVERY_FIGURE}</p>
      </div>

      {ward.range && (
        <>
          <h3 className={SECTION}>What the range means</h3>
          <p className="!mb-0 text-small">
            {RANGE_MEANING}
            {small && ` ${small}`}
            {weak && ` ${weak}`}
          </p>
        </>
      )}

      <h3 className={SECTION}>The 2020 wards it came from</h3>
      {ward.sources.length === 0 ? (
        <p className="!mb-0 text-small">
          No 2020 ward is listed: none moved 1 person or more to this ward.
        </p>
      ) : (
        <table className="w-full border-collapse text-left text-small tabular-nums">
          <thead>
            <tr>
              <th scope="col" className={`${CELL} font-semibold`}>
                2020 ward code
              </th>
              <th scope="col" className={`${CELL} font-semibold`}>
                Share of its figure moved here
              </th>
              <th scope="col" className="border-b border-rule py-1 text-right font-semibold">
                People
              </th>
            </tr>
          </thead>
          <tbody>
            {ward.sources.map((source) => (
              <tr key={source.wardId2020}>
                <th scope="row" className={`${CELL} font-normal`}>
                  {source.wardId2020}
                </th>
                <td className={CELL}>{shareText(source.share)}</td>
                <td className="border-b border-rule py-1 text-right">{count(source.people)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <div className="mt-5 rounded bg-brand-50 p-4">
        <h3 className="!m-0 !font-sans !text-small font-semibold">{MODEL_LABEL}</h3>
        {ward.model ? (
          <>
            <p className="!mb-1 mt-1 font-display text-h2 tabular-nums lining-nums">
              {count(ward.model.estimate)} people
            </p>
            <p className="!mb-2 text-small tabular-nums">
              90% interval: {count(ward.model.low)} to {count(ward.model.high)} people.
            </p>
            <p className="!mb-2 text-small">
              {INTERVAL_NOTE}
              {ward.basis !== 'unchanged' && ` ${UNMEASURED_NOTE}`}
            </p>
            <p className="!mb-0 text-small">{BESIDE_EVERY_FIGURE}</p>
          </>
        ) : (
          <p className="!mb-0 mt-1">{ward.modelNote && MODEL_NOTES[ward.modelNote]}</p>
        )}
      </div>

      <h3 className={SECTION}>Notes</h3>
      <ul className="!mb-0 text-small">
        {ward.veryUncertain && <li>{VERY_UNCERTAIN_NOTE}</li>}
        <li>{SOURCE_NOTE}</li>
        {ward.model && (
          <li>
            {DIFFERENCE_NOTE} {NOT_INDEPENDENT_NOTE}
          </li>
        )}
        <li>{USE_LINE}</li>
      </ul>

      <h3 className={SECTION}>Credits</h3>
      <p className="!mb-1 text-caption">
        Stats SA (Ward Level Small Area Population Estimates, 2022), Municipal Demarcation Board
        (2026 ward boundaries), Google Open Buildings 2.5D Temporal.
      </p>
      <p className="!mb-0 text-caption">
        Prior work: Daniel de Kadt and Lethokuhle Sikosana,{' '}
        <a className="link [overflow-wrap:anywhere]" href={PRIOR_WORK_URL}>
          {PRIOR_WORK_URL}
        </a>
      </p>
    </article>
  )
}
