import type { Metadata } from 'next'
import Link from 'next/link'
import { BarChart } from '@/components/BarChart'
import { TableFigure, td, th } from '@/components/TableFigure'
import {
  count,
  decimal,
  districtName,
  factorRange,
  methodName,
  numberWord,
  percent,
  shortMethodName,
  signed,
} from '@/lib/format'
import { MIN_LISTED_MUNICIPALITIES, loadResults } from '@/lib/results'
import { compareWithBest, summariseCoverage, targetText } from '@/lib/summary'

export const metadata: Metadata = {
  title: 'Results: 2022 ward population model estimates, Western Cape pilot',
}

export default function ResultsPage() {
  const results = loadResults()
  const notice = results.pilot_notice
  const target = targetText(results)
  const level = Math.round(results.interval_level * 100)
  const coverage = summariseCoverage(results)
  const modelRow = results.model[0]
  const municipal = results.municipal_summary
  const municipalLevel = Math.round(municipal.interval_level * 100)
  const comparisons = (
    ['median_abs_pct_error', 'rmse_log_density', 'median_abs_municipal_error'] as const
  )
    .map((metric) => compareWithBest(results, metric))
    .filter((c) => c !== null)

  const byError = [...results.model_beside_baselines].sort(
    (a, b) => a.median_abs_pct_error - b.median_abs_pct_error,
  )
  const errorBars = byError.map((row) => ({
    label: shortMethodName(row.method),
    value: row.median_abs_pct_error,
    emphasis: row.method === 'LightGBM',
  }))
  const errorAxisMax = Math.max(1, ...errorBars.map((b) => b.value))
  const errorDescription =
    'Horizontal bars of median absolute percentage error against Stats SA ward-level estimates, ' +
    'lowest first. ' +
    byError.map((r) => `${methodName(r.method)}: ${percent(r.median_abs_pct_error)}`).join('. ') +
    '. The model estimate is the filled green bar. The same numbers are in the table above.'

  const coverageBars = results.coverage_by_district.map((row) => ({
    label: row.district_code === 'All' ? 'All wards' : row.district_code,
    value: row.coverage,
    emphasis: row.district_code === 'All',
  }))
  const coverageDescription =
    `Horizontal bars of the share of wards whose Stats SA figure falls inside the ` +
    `${level}% interval, by held-out district. The target band is ${target}. ` +
    results.coverage_by_district
      .map((r) => `${districtName(r.district_code)}: ${percent(r.coverage)} of ${r.wards} wards`)
      .join('. ') +
    '. The same numbers are in the coverage table.'

  return (
    <div className="prose-page">
      <h1 className="font-display text-h1">
        Results: 2022 model estimates compared with Stats SA
      </h1>
      <p className="mt-4 text-lede">
        Every figure here is a model estimate, compared with Stats SA&rsquo;s ward-level estimates
        for 2022 on the 2020 ward boundaries. Where the two differ, the difference shows two
        methods disagree. It does not show which is closer.
      </p>

      <h2>How to read these numbers</h2>
      <ul>
        {results.notes
          .filter((note) => !note.startsWith('Percentages are fractions'))
          .map((note) => (
          <li key={note}>{note}</li>
        ))}
        <li>
          The summary figures below come from one run over {modelRow ? count(modelRow.wards) : 'the'}{' '}
          pilot wards, so they have no interval of their own. Where a measured spread exists it is
          shown: the share of wards within 10%, 25% and 50%, the random against district-held-out
          gap, and the district-by-district interval coverage.
        </li>
        <li>
          There is no map, no boundary drawing and no per-ward table on this site. Ward polygons
          are not ours to redistribute, and the per-ward table is not public in the pilot.
        </li>
      </ul>

      <h2>The model beside the baselines</h2>
      <p>
        The baselines are simple methods run on the same district-held-out folds. A model is only
        worth publishing if it beats them. The best baseline differs by metric, so the model is
        compared with the best one for each.
      </p>
      <TableFigure
        caption="Model estimate beside baselines, leaving one district out (2022 ward population)"
        pilotNotice={notice}
        empty={results.model_beside_baselines.length === 0}
      >
        <thead>
          <tr>
            <th scope="col" className={th}>Method</th>
            <th scope="col" className={th}>Median ward error</th>
            <th scope="col" className={th}>Within 10%</th>
            <th scope="col" className={th}>Within 25%</th>
            <th scope="col" className={th}>Within 50%</th>
            <th scope="col" className={th}>RMSE log density</th>
            <th scope="col" className={th}>Mean signed log error</th>
            <th scope="col" className={th}>Median municipal error</th>
            <th scope="col" className={th}>Wards</th>
          </tr>
        </thead>
        <tbody>
          {results.model_beside_baselines.map((row) => (
            <tr key={row.method} className={row.method === 'LightGBM' ? 'bg-brand-50' : ''}>
              <th scope="row" className={`${td} font-semibold`}>
                {methodName(row.method)}
                {row.method === 'LightGBM' ? ' (model estimate)' : ' (baseline)'}
              </th>
              <td className={td}>{percent(row.median_abs_pct_error)}</td>
              <td className={td}>{percent(row.within_10pct)}</td>
              <td className={td}>{percent(row.within_25pct)}</td>
              <td className={td}>{percent(row.within_50pct)}</td>
              <td className={td}>{decimal(row.rmse_log_density)}</td>
              <td className={td}>{signed(row.mean_signed_log_error)}</td>
              <td className={td}>{percent(row.median_abs_municipal_error)}</td>
              <td className={td}>{count(row.wards)}</td>
            </tr>
          ))}
        </tbody>
      </TableFigure>
      <ul>
        {comparisons.map((c) => (
          <li key={c.metric}>{c.sentence}</li>
        ))}
      </ul>
      <p>
        Errors are absolute percentage errors against Stats SA&rsquo;s ward-level estimate. Mean
        signed log error below zero means the method runs low on average. Stats SA&rsquo;s figures
        are estimates too, so these numbers measure agreement with that product.
      </p>

      <figure className="my-6">
        <BarChart
          id="chart-error"
          title="Median error: model estimate against baselines"
          description={errorDescription}
          bars={errorBars}
          axisMax={errorAxisMax}
          axisLabel="Lower means a smaller gap to the Stats SA figure"
        />
        <figcaption className="mt-2 text-caption text-muted">
          Median ward error against Stats SA&rsquo;s ward-level estimates, leaving one district
          out. Filled green: the model estimate. Grey: baselines. Values are in the table above.
          {' '}{notice}
        </figcaption>
      </figure>

      <h2>Random folds against whole districts held out</h2>
      <p>
        A random split puts neighbouring wards in both the training and the test set, which makes
        a method look better than it is. Leaving a whole district out is the fairer test. The gap
        between the two columns is a measured spread: it shows how much of a method&rsquo;s score
        depends on having seen the neighbours.
      </p>
      <TableFigure
        caption="Median ward error: random 5-fold (reference only) against one district held out"
        pilotNotice={notice}
        empty={results.random_vs_spatial.length === 0}
      >
        <thead>
          <tr>
            <th scope="col" className={th}>Method</th>
            <th scope="col" className={th}>Random 5-fold (reference only)</th>
            <th scope="col" className={th}>One district held out</th>
            <th scope="col" className={th}>Gap, points</th>
          </tr>
        </thead>
        <tbody>
          {results.random_vs_spatial.map((row) => {
            const gap =
              (row.pilot_wc_median_abs_pct_error - row.random_5fold_median_abs_pct_error) * 100
            return (
              <tr key={row.method}>
                <th scope="row" className={`${td} font-semibold`}>{methodName(row.method)}</th>
                <td className={td}>{percent(row.random_5fold_median_abs_pct_error)}</td>
                <td className={td}>{percent(row.pilot_wc_median_abs_pct_error)}</td>
                <td className={td}>{gap >= 0 ? '+' : ''}{gap.toFixed(1)}</td>
              </tr>
            )
          })}
        </tbody>
      </TableFigure>

      <h2>Interval coverage by district</h2>
      <p>
        Each model estimate comes with a {level}% interval. The interval for a district is set
        only from the other districts. Coverage is the share of wards whose Stats SA figure falls
        inside the interval. The target for coverage over all pilot wards is {target}. Coverage is
        measured, not guaranteed.
      </p>
      {coverage.overall && (
        <p className="rounded border-2 border-ink px-4 py-3 font-semibold" data-coverage-statement>
          Coverage over all {count(coverage.overall.wards)} wards is{' '}
          {percent(coverage.overall.coverage)}.{' '}
          {coverage.insideTarget
            ? `That is inside the ${target} target.`
            : `That missed the ${target} target.`}{' '}
          The median interval is {percent(coverage.overall.median_width_pct, 0)} of the estimate
          wide.
        </p>
      )}
      <TableFigure
        caption={`Coverage of the ${level}% interval, by held-out district`}
        pilotNotice={notice}
        empty={results.coverage_by_district.length === 0}
      >
        <thead>
          <tr>
            <th scope="col" className={th}>District</th>
            <th scope="col" className={th}>Wards</th>
            <th scope="col" className={th}>Calibration wards</th>
            <th scope="col" className={th}>Interval, times the estimate</th>
            <th scope="col" className={th}>Coverage</th>
            <th scope="col" className={th}>Below the interval</th>
            <th scope="col" className={th}>Above the interval</th>
            <th scope="col" className={th}>Median width, % of estimate</th>
          </tr>
        </thead>
        <tbody>
          {results.coverage_by_district.map((row) => (
            <tr key={row.district_code}>
              <th scope="row" className={`${td} font-semibold`}>{districtName(row.district_code)}</th>
              <td className={td}>{count(row.wards)}</td>
              <td className={td}>
                {row.calibration_wards === null ? 'not applicable' : count(row.calibration_wards)}
              </td>
              <td className={td}>{factorRange(row.width_log)}</td>
              <td className={td}>{percent(row.coverage)}</td>
              <td className={td}>{row.below}</td>
              <td className={td}>{row.above}</td>
              <td className={td}>{percent(row.median_width_pct, 0)}</td>
            </tr>
          ))}
        </tbody>
      </TableFigure>
      <p>
        &ldquo;Below&rdquo; counts wards whose Stats SA figure is under the interval, so the model
        ran high there. &ldquo;Above&rdquo; counts wards whose figure is over it, so the model ran
        low. The interval covers model error only. It does not cover uncertainty in Stats
        SA&rsquo;s figures.
      </p>

      <figure className="my-6">
        <BarChart
          id="chart-coverage"
          title={`Coverage of the ${level}% interval by district, against the ${target} target`}
          description={coverageDescription}
          bars={coverageBars}
          axisMax={1}
          band={{ from: results.coverage_target[0], to: results.coverage_target[1], label: `target ${target}` }}
          axisLabel="Share of wards inside the interval"
        />
        <figcaption className="mt-2 text-caption text-muted">
          Coverage by held-out district. The gold band is the {target} target for all wards
          together; per-district coverage has no mark of its own. Values are in the table above.
          {' '}{notice}
        </figcaption>
      </figure>

      <h3>Few districts, so rough figures</h3>
      <p>
        With {coverage.districts.length} districts these coverage figures are rough. Any two
        districts share {Math.max(coverage.districts.length - 2, 0)} of their{' '}
        {Math.max(coverage.districts.length - 1, 0)} calibration districts.
        {coverage.smallest && coverage.onWardPoints !== null
          ? ` In the smallest district, ${coverage.smallest.district_code} with ${coverage.smallest.wards} wards, one ward moves coverage by ${coverage.onWardPoints.toFixed(1)} points.`
          : ''}
      </p>

      {coverage.cityRow && (
        <>
          <h3>Where the intervals fall short: Cape Town</h3>
          <p>
            Cape Town&rsquo;s coverage is {percent(coverage.cityRow.coverage)}
            {coverage.districts.every(
              (r) => r === coverage.cityRow || r.coverage > (coverage.cityRow?.coverage ?? 0),
            )
              ? `, the lowest of the ${numberWord(coverage.districts.length)} districts`
              : ''}
            . The shortfall is the model&rsquo;s, not the place&rsquo;s. Of its{' '}
            {coverage.cityRow.wards} wards, {coverage.cityRow.above} have a Stats
            SA figure above the interval and {coverage.cityRow.below} below, so the model estimates
            there run low.
          </p>
          <p>
            The likely reason is size. Cape Town&rsquo;s wards hold about 3.6 to 6 times the
            people of wards elsewhere in the Western Cape (a median of 36,410, against 6,014 to
            10,012 in the other districts, medians of Stats SA&rsquo;s ward-level small area
            population estimates, 2022). When Cape Town is held out, the model has never seen wards
            that large, and an interval width set from the other districts is too narrow for
            it. This is the explanation from the project&rsquo;s data notes. It was not tested
            separately.
          </p>
        </>
      )}

      <h2>Municipal intervals: a summary only</h2>
      <p>
        Summing a municipality&rsquo;s ward estimates gives a municipal model estimate. Each one
        also gets a {municipalLevel}% interval, with one width per held-out district, set only
        from the municipalities in the other districts. This page shows how many of Stats
        SA&rsquo;s municipal totals (Census 2022, which Stats SA&rsquo;s ward-level small area
        population estimates add up to) fall inside their interval. It names no municipality and
        shows no municipal estimate, interval or difference.
      </p>
      <p className="rounded border-2 border-ink px-4 py-3 font-semibold" data-municipal-statement>
        Stats SA&rsquo;s total falls inside the interval for {municipal.inside} of{' '}
        {municipal.municipalities} municipalities ({percent(municipal.coverage)}). The median
        interval is {percent(municipal.median_width_pct, 0)} of the estimate wide. The median
        municipal error of the estimates is {percent(municipal.median_abs_municipal_error)}.
      </p>
      <TableFigure
        caption={`Municipal totals inside the ${municipalLevel}% interval, by held-out district (districts with ${MIN_LISTED_MUNICIPALITIES} or more municipalities)`}
        pilotNotice={notice}
        empty={results.municipal_coverage_by_district.length === 0}
      >
        <thead>
          <tr>
            <th scope="col" className={th}>District</th>
            <th scope="col" className={th}>Municipalities</th>
            <th scope="col" className={th}>Calibration municipalities</th>
            <th scope="col" className={th}>Inside the interval</th>
            <th scope="col" className={th}>Below the interval</th>
            <th scope="col" className={th}>Above the interval</th>
          </tr>
        </thead>
        <tbody>
          {results.municipal_coverage_by_district.map((row) => (
            <tr key={row.district_code}>
              <th scope="row" className={`${td} font-semibold`}>{districtName(row.district_code)}</th>
              <td className={td}>{row.municipalities}</td>
              <td className={td}>{row.calibration_municipalities}</td>
              <td className={td}>{row.inside}</td>
              <td className={td}>{row.below}</td>
              <td className={td}>{row.above}</td>
            </tr>
          ))}
          <tr className="bg-brand-50">
            <th scope="row" className={`${td} font-semibold`}>All municipalities</th>
            <td className={td}>{municipal.municipalities}</td>
            <td className={td}>not applicable</td>
            <td className={td}>{municipal.inside}</td>
            <td className={td}>{municipal.below}</td>
            <td className={td}>{municipal.above}</td>
          </tr>
        </tbody>
      </TableFigure>
      <ul>
        <li>
          Coverage is measured in held-out districts, not guaranteed. There is no target for it:
          the rule was fixed before the first run and is kept whatever coverage comes out.
        </li>
        <li>
          With {municipal.municipalities} municipalities in {municipal.districts} districts these
          counts are rough: one municipality moves coverage by about{' '}
          {Math.round(100 / Math.max(municipal.municipalities, 1))} points.
        </li>
        <li>
          Cape Town is one municipality and also its own district, so its width comes only from
          the smaller municipalities elsewhere.
        </li>
        <li data-small-districts>
          Districts with fewer than {MIN_LISTED_MUNICIPALITIES} municipalities are counted in the
          overall figure but not listed on their own (Cape Town is one municipality and also its
          own district).
        </li>
        <li>
          The interval covers model error only. It does not cover uncertainty in Stats SA&rsquo;s
          figures or in the census itself.
        </li>
        <li>
          A difference between a model estimate and a Stats SA total shows that two methods
          disagree. It does not show which is closer.
        </li>
      </ul>

      <p className="mt-10">
        See <Link href="/method/" className="link">method and limits</Link> for how the estimates
        and intervals are made and what they are not for.
      </p>
    </div>
  )
}
