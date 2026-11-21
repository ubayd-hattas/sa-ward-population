import type { Metadata } from 'next'
import Link from 'next/link'
import { numberWord, percent } from '@/lib/format'
import { loadResults } from '@/lib/results'
import { summariseCoverage, targetText } from '@/lib/summary'

export const metadata: Metadata = {
  title: 'Method and limits: 2022 ward population model estimates, Western Cape pilot',
}

export default function MethodPage() {
  const results = loadResults()
  const coverage = summariseCoverage(results)
  const target = targetText(results)
  const level = Math.round(results.interval_level * 100)
  const otherCoverage = coverage.districts
    .filter((r) => r.district_code !== 'CPT')
    .map((r) => r.coverage)
  const others =
    otherCoverage.length > 0
      ? { low: Math.min(...otherCoverage), high: Math.max(...otherCoverage) }
      : null

  return (
    <div className="prose-page">
      <h1 className="font-display text-h1">Method and limits</h1>
      <p className="mt-4 text-lede">
        What the model estimate is, how it was made and tested, and what it should not be used
        for. This is a student project using open data. It is independent of Stats SA and is not
        an assessment of the census.
      </p>

      <h2>What a model estimate is here</h2>
      <p>
        For each 2020 ward in the Western Cape, a model estimates how many people lived there in
        2022, using only satellite-derived data about buildings and the land around them, plus the
        ward&rsquo;s area. No census figure of any year goes into the model as an input, and
        neither does the ward&rsquo;s name or its coordinates. Every estimate is shown with an
        interval.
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
          and volume, size groups), the Global Human Settlement Layer (built-up surface and
          volume), night-time lights, land cover and terrain, summarised over each ward, with
          the ward&rsquo;s own area. They are reduced in Google Earth Engine, so no raw building
          data is kept locally.
        </li>
        <li>
          The model is LightGBM with small trees and fixed settings chosen before any score was
          seen. There was no tuning, because a pilot this small is too few to tune on without
          fooling ourselves.
        </li>
      </ul>

      <h2>How it is tested</h2>
      <ul>
        <li>
          The comparison figure is Stats SA&rsquo;s Ward Level Small Area Population Estimates
          for 2022. The model is trained on them, so the results measure agreement with that
          product. They are estimates too: 97.3% of wards carry Post-enumeration-adjusted Census
          2022 figures, 119 wards carry values raked from the 2011 distribution, and 287 wards had
          an unresolved collection status. Stats SA does not say which wards are which.
        </li>
        <li>
          The pilot test leaves one whole district out at a time. The estimate for a ward comes
          from a model that never saw that ward&rsquo;s district. A random split would look
          better because neighbouring wards look alike, so it is shown for reference only.
        </li>
        <li>
          Simple baselines run on the same folds. The model is only worth showing if it beats
          them, and it is compared with the best baseline for each measure.
        </li>
        <li>
          A shuffled-target check ran: with ward populations shuffled between wards, the model
          did worse than a constant guess. That rules out the target reaching the model through
          the features. It does not prove there is no other leak.
        </li>
      </ul>

      <h2>How the intervals are made</h2>
      <p>
        Each {level}% interval multiplies and divides the estimate by one factor per district. The
        factor is set from model errors on the other districts, each predicted by a model
        trained without it. The interval covers model error only. It does not cover uncertainty in
        Stats SA&rsquo;s figures or in the census. Its coverage is measured, not guaranteed,
        because districts are not interchangeable.
      </p>

      <h2>Where the intervals fall short: Cape Town</h2>
      {coverage.overall ? (
        <>
          <p data-coverage-statement className="font-semibold">
            Coverage of the {level}% interval over all {coverage.overall.wards} pilot wards was{' '}
            {percent(coverage.overall.coverage)}.{' '}
            {coverage.insideTarget
              ? `That is inside the ${target} target.`
              : `That missed the ${target} target.`}
          </p>
          <p>
            With {numberWord(coverage.districts.length)} districts this figure is rough
            {coverage.smallest && coverage.onWardPoints !== null
              ? `: in the smallest district, ${coverage.smallest.district_code} with ${coverage.smallest.wards} wards, one ward moves coverage by ${coverage.onWardPoints.toFixed(1)} points`
              : ''}
            . The{' '}
            <Link href="/" className="link">results page</Link> has the detail.
          </p>
          {coverage.cityRow && (
            <p>
              The shortfall is the model&rsquo;s, not the place&rsquo;s. Cape Town&rsquo;s coverage
              was {percent(coverage.cityRow.coverage)}. Its wards hold about 3.6 to 6 times the
              people of wards in the other districts (medians of Stats SA&rsquo;s ward-level small area
              population estimates, 2022), so when it is held out the model has seen
              nothing like them. This is the likely reason, and it was not tested separately.
            </p>
          )}
          {others && (
            <p>
              In the other districts coverage ranged from {percent(others.low)} to{' '}
              {percent(others.high)}.
              {coverage.smallest
                ? ` The smallest district, ${coverage.smallest.district_code}, has ${coverage.smallest.wards} wards, too few to read much into.`
                : ''}{' '}
              The result is recorded as measured. The rules were fixed before the first run and
              were not changed afterwards.
            </p>
          )}
        </>
      ) : (
        <p role="status">This release has no overall coverage row.</p>
      )}
      <p>
        See the <Link href="/" className="link">results page</Link> for the numbers by district.
      </p>

      <h2>Limits</h2>
      <ul>
        <li>
          <strong>Pilot only.</strong> The pilot has too few districts for an accuracy claim. These
          figures show the pipeline works and will change when other provinces are added.
        </li>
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
          <strong>Unusual wards.</strong> Small wards and unusual wards have the largest
          percentage differences.
        </li>
        <li>
          <strong>No census-informed model.</strong> A planned model that used Census 2011
          figures was dropped after its own test failed. This site shows the buildings-only
          model.
        </li>
      </ul>

      <h2>Not for</h2>
      <p>
        These estimates are not for allocating funds or services, for legal or electoral
        processes, for anything that needs current or official figures, or for any use finer than
        a ward. Official figures are the ones to use for official purposes. Areas where
        independent estimates differ from Stats SA&rsquo;s may deserve a closer look, and nothing
        more should be read into them.
      </p>

      <h2>What this site leaves out</h2>
      <p>
        There is no map and no ward table. Ward boundaries are not ours to redistribute, and the
        per-ward table is not part of the public pilot. This site shows results and charts only.
      </p>
    </div>
  )
}
