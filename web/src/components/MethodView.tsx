import Link from 'next/link'
import { NewWardsMethod } from '@/components/NewWardsMethod'
import { FIGURES, INTERVAL_NOTE } from '@/lib/figures'

const th = 'border-t border-rule px-3 py-2 align-bottom font-semibold'
const td = 'border-t border-rule px-3 py-2 align-top tabular-nums'

// True only in a build with the 2026-ward page.
const NEW_WARDS = process.env.NEW_WARDS === '1'

export function MethodView({ municipal }: { /** False when the release withholds the municipal files (W17). */ municipal: boolean }) {
  const f = FIGURES
  return (
    <div className="prose-page">
      <h1 className="font-display text-h1">Method and limits</h1>
      <p className="mt-4 text-lede">
        What the model estimate is, how it was made and tested, how wide its intervals are, and
        what it should not be used for. This is a student project using open data. It is
        independent of Stats SA and is not an assessment of the census.
      </p>

      <h2>What a model estimate is here</h2>
      <p>
        For each of the {f.wards.toLocaleString('en-ZA')} 2020 wards, a model estimates how many
        people lived there in 2022. It uses only satellite-derived data about buildings and the
        land around them, plus the ward&rsquo;s area. No census figure of any year is an
        input, and neither are population products, the ward&rsquo;s name, its province or its
        coordinates. The model does learn from Stats SA&rsquo;s 2022 ward figures, which are its
        training target, so it is not independent of them in that sense. Every estimate is shown with an interval.
      </p>

      <h2>How it is made</h2>
      <ul>
        <li>
          One row per ward. The model predicts the logarithm of population density, then turns
          that back into people. On a log scale a 10% miss means the same thing in a small ward
          and a large one.
        </li>
        <li>
          Inputs come from Google&rsquo;s Open Buildings (building count, footprint area, height
          and volume, size groups), the Global Human Settlement Layer, night-time lights, land
          cover and terrain, summarised over each ward. They are reduced in Google Earth Engine,
          so no raw building data is kept locally.
        </li>
        <li>
          The model is LightGBM, a gradient-boosted tree model, and the estimate is its median
          prediction turned back into people.
        </li>
      </ul>

      <h2>How it is tested</h2>
      <ul>
        <li>
          The comparison figure is Stats SA&rsquo;s Ward Level Small Area Population Estimates for
          2022. The model is trained on them, so the results measure agreement with that product.
          They are estimates too: for {f.statsSa.pesAdjusted.toLocaleString('en-ZA')} wards
          they are Post-enumeration-adjusted Census 2022 figures, for {f.statsSa.raked} wards they
          are raked from the Census 2011 distribution, and {f.statsSa.unresolved} wards had an
          unresolved collection status. Stats SA does not say which wards are which.
        </li>
        <li>
          The test holds out whole districts. Every published estimate comes from a model that
          never saw that ward&rsquo;s district. A random split would look better because
          neighbouring wards look alike, so it is not used for the published figures.
        </li>
      </ul>

      <h2>How the intervals are made</h2>
      <p>
        Each 90% interval comes from quantile regression, with its width adjusted using
        model errors on other districts, each predicted by a model trained without them. {INTERVAL_NOTE}{' '}
        Coverage is measured, not guaranteed, because districts are not interchangeable.
      </p>
      <p data-coverage-statement className="font-semibold">
        Over all {f.wards.toLocaleString('en-ZA')} wards, Stats SA&rsquo;s figure fell inside the
        90% interval for {f.coverage90Percent}% of wards. The target range, set before the run,
        was {f.targetLow} to {f.targetHigh}%.
      </p>

      <h2>How wide the intervals are</h2>
      <p>
        The intervals are wide. These figures are the width of the 90% interval as a share of the
        model estimate, over all {f.wards.toLocaleString('en-ZA')} wards, from the
        district-held-out run.
      </p>
      <div
        tabIndex={0}
        role="region"
        aria-label="Width of the 90% intervals (scrollable)"
        className="my-4 overflow-x-auto rounded border border-rule"
      >
        <table className="w-full min-w-[22rem] border-collapse text-left text-small">
          <caption className="bg-subtle px-3 py-2 text-left font-semibold">
            Width of the 90% intervals, as a share of the model estimate
          </caption>
          <thead>
            <tr>
              <th scope="col" className={th}>Measure</th>
              <th scope="col" className={th}>Value</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row" className={`${td} font-semibold`}>Median interval</th>
              <td className={td}>{f.medianWidthPercent}% of the estimate</td>
            </tr>
            <tr>
              <th scope="row" className={`${td} font-semibold`}>For 10% of wards, wider than</th>
              <td className={td}>{f.tail10Percent}% of the estimate</td>
            </tr>
            <tr>
              <th scope="row" className={`${td} font-semibold`}>For 1% of wards, wider than</th>
              <td className={td}>{f.tail1Percent}% of the estimate</td>
            </tr>
            <tr>
              <th scope="row" className={`${td} font-semibold`}>The widest interval</th>
              <td className={td}>{f.widestTimes} times as wide as its estimate</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        The percentiles are interpolated between wards. In plain terms: for a typical ward the
        range from low end to high end is about as large as the estimate itself, and for a few
        wards it is many times larger. Read the interval before the point estimate.
      </p>

      <h2 id="pooled-types">Wards in small settlement types</h2>
      <p data-pooled-caveat>
        Each ward gets a settlement type from fixed rules on its building features. Some types
        have fewer than 30 wards each, so the results pool them. Together they hold{' '}
        {f.pooled.wards} wards. These are areas where independent estimates differ most from
        Stats SA&rsquo;s figures: {f.pooled.medianDifferencePercent}% at the median.
      </p>
      <ul>
        <li>
          Their intervals are wider and less reliable. The median 90% interval is{' '}
          {f.pooled.medianWidthPercent}% of the estimate. It held Stats SA&rsquo;s figure for{' '}
          {f.pooled.coveragePercent}% of them when districts were held out, and for{' '}
          {f.pooled.coverageLeaveOneProvincePercent}% when a whole province was held out. For all
          wards the district-held-out figure is {f.coverage90Percent}%.
        </li>
        <li>
          The <code className="font-mono text-caption">difference_pct</code> in the ward table is
          published for every ward, these included. For these wards it is often large. Building
          footprints may say little about how many people live in a tall building or in a very
          empty ward.
        </li>
        <li>
          Read any single estimate in a ward of this kind with that in mind. The result describes
          the estimates and does not say which figure is closer.
        </li>
      </ul>
      <p>
        The ward lookup treats every ward the same and does not flag these wards. The{' '}
        <code className="font-mono text-caption">settlement_type</code> column in the downloaded
        ward table gives each ward&rsquo;s type.
      </p>

      {municipal && (
        <>
      <h2>Municipal totals</h2>
      <p>
        A municipal estimate is the sum of its wards&rsquo; model estimates. Its 90% interval is
        made separately, by scoring whole municipalities. The ward interval ends do not add up to
        a municipal interval. The{' '}
        <Link href="/municipalities/" className="link">municipality table</Link> shows each
        estimate beside Stats SA&rsquo;s figure, and is not ranked.
      </p>
        </>
      )}

      {NEW_WARDS && <NewWardsMethod />}

      <h2>Limits</h2>
      <ul>
        <li>
          <strong>Buildings are not people.</strong> Open Buildings does not say what a building
          is used for. Factories, sheds, schools and empty holiday homes count the same as homes.
        </li>
        <li>
          <strong>Detection varies.</strong> Dense informal settlement, tree cover and cloud make
          building detection less reliable.
        </li>
        <li>
          <strong>Dates do not match exactly.</strong> Census night was in early 2022. Building
          layers are mid-year or undated.
        </li>
        <li>
          <strong>2020 wards only.</strong> The 2026 elections use different wards, and these
          estimates do not carry over to them.
        </li>
        <li>
          <strong>One year.</strong> These are 2022 figures. They are not current population
          figures and do not look forward.
        </li>
        <li>
          <strong>Unusual wards.</strong> Differences are larger for some kinds of ward. The
          pooled small settlement types described above are one example, and the per-province table
          in <code className="font-mono text-caption">docs/results.md</code>, in the project
          repository, gives the differences by province.
        </li>
        <li>
          <strong>Neighbouring wards have related errors.</strong> The differences between the
          estimates and Stats SA&rsquo;s figures cluster in space: Moran&rsquo;s I of the log
          errors is 0.363, so neighbouring wards tend to differ from Stats SA&rsquo;s figures in the
          same direction.
        </li>
        <li>
          <strong>Coverage varies by province.</strong> Nationally the 90% interval holds
          Stats SA&rsquo;s figure for 90.9% of wards, against a target of 88 to 92%. Two provinces
          fall below 88%. In the Northern Cape the share is 84.9% when whole districts are held
          out and 76.7% when the whole province is held out. In Gauteng it is 87.3% and 85.1%.
        </li>
        <li>
          <strong>No census-informed model.</strong> A planned model that used Census 2011
          figures was dropped after its own test failed.{' '}
          {NEW_WARDS
            ? 'The model on this site uses buildings and land data only.'
            : 'This site shows the buildings-only model.'}
        </li>
      </ul>

      <h2>Not for</h2>
      <p>
        {NEW_WARDS ? 'The 2020-ward estimates' : 'These estimates'} are not for allocating funds or services, for legal or electoral
        processes, for anything that needs current or official figures, or for any use finer than
        a ward. Official figures are the ones to use for official purposes. Areas where
        independent estimates differ from Stats SA&rsquo;s may deserve a closer look, and nothing
        more should be read into them.
      </p>

      <h2>What this site leaves out</h2>
      <p>
        The <Link href="/map/" className="link">map</Link> has no background map and no boundary
        download. Every ward&rsquo;s estimate and interval is also in the{' '}
        <Link href="/wards/" className="link">ward lookup</Link> and the{' '}
        <Link href="/downloads/" className="link">downloads</Link>.{' '}
        {municipal && (
          <>
            Municipal totals are in the{' '}
            <Link href="/municipalities/" className="link">municipality table</Link>.{' '}
          </>
        )}
        Places are not ranked by the size of a difference.
      </p>
    </div>
  )
}
