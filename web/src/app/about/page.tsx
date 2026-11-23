import type { Metadata } from 'next'
import { loadManifest, loadResults } from '@/lib/results'

export const metadata: Metadata = {
  title: 'About: 2022 ward population model estimates, Western Cape pilot',
}

export default function AboutPage() {
  const results = loadResults()
  const manifest = loadManifest()
  const resultsHash = manifest.files['results.json']

  return (
    <div className="prose-page">
      <h1 className="font-display text-h1">About</h1>
      <p className="mt-4 text-lede">
        An independent student project that estimates the 2022 population of South African wards
        from open satellite-derived building data. It is not affiliated with Statistics South
        Africa and is not endorsed by it.
      </p>

      <h2>What this is not</h2>
      <ul>
        <li>It is not an official statistic and not a Stats SA product.</li>
        <li>It is not a current population figure. Everything here describes 2022.</li>
        <li>
          Its pilot figures are not the project&rsquo;s accuracy. See the pilot notice at the top
          of each page.
        </li>
      </ul>

      <h2>Status</h2>
      <p>
        This is a preview of the Western Cape pilot. It is not indexed by search engines and is
        not announced or linked from other sites. The release shown is {manifest.model_version},
        written {manifest.written}.
        {resultsHash ? (
          <>
            {' '}The SHA-256 of its results file is{' '}
            <code className="break-all font-mono text-caption">{resultsHash}</code>.
          </>
        ) : null}
      </p>

      <h2>Data and licences</h2>
      <p>
        The full text is in <code className="font-mono text-caption">LICENSE-DATA.md</code> in the
        project repository. In short:
      </p>
      <ul>
        <li>
          <strong>Code</strong> is under the MIT licence.
        </li>
        <li>
          <strong>Columns this project computes</strong> (model estimates and prediction
          intervals) are under{' '}
          <a className="link" href="https://creativecommons.org/licenses/by-nc/4.0/">
            Creative Commons Attribution-NonCommercial 4.0
          </a>
          .
        </li>
        <li>
          <strong>Statistics South Africa.</strong> The comparison figures are Stats SA&rsquo;s
          Ward Level Small Area Population Estimates, 2022. They stay under Stats SA&rsquo;s own
          terms, and the analysis on this site is this project&rsquo;s own. Stats SA data and
          anything reprocessed from it may not be sold without Stats SA&rsquo;s prior written
          permission.
        </li>
        <li>
          <strong>Google Open Buildings</strong> (2.5D Temporal v1 and V3 polygons), by Google
          Research, under{' '}
          <a className="link" href="https://creativecommons.org/licenses/by/4.0/">
            CC BY 4.0
          </a>
          .
        </li>
        <li>
          <strong>ESA WorldCover</strong> v200 (2021), European Space Agency, under CC BY 4.0.
        </li>
        <li>
          <strong>VIIRS night-time lights</strong>, annual V2.2, Earth Observation Group,
          Colorado School of Mines.
        </li>
        <li>
          <strong>Global Human Settlement Layer</strong>, R2023A, European Commission Joint
          Research Centre.
        </li>
        <li>
          <strong>SRTM terrain</strong>, NASA JPL (2013),{' '}
          <span className="[overflow-wrap:anywhere]">doi:10.5067/MEASURES/SRTM/SRTMGL1.003</span>.
        </li>
      </ul>

      <h2>Data this site reads</h2>
      <p>
        The site is built from two public release files, a results file and a manifest. It
        carries no ward table and no boundary data.
      </p>

      <h2>Author and contact</h2>
      <p>
        Ubayd Hattas is a first-year BSc student in Computer Science, Statistics and Data Science
        at the University of Cape Town. This is an independent project. It is not affiliated with
        Stats SA, the University of Cape Town or the Municipal Demarcation Board, and it is not an
        official statistic.
      </p>
      <p>
        Email corrections or questions about the method to{' '}
        <a
          className="link [overflow-wrap:anywhere]"
          href="mailto:uhattas@gmail.com"
          aria-label="Email Ubayd Hattas at uhattas@gmail.com"
        >
          uhattas@gmail.com
        </a>
        . The pilot is quiet and not for general sharing yet.
      </p>
      <p className="text-caption text-muted">{results.disclaimer}</p>
    </div>
  )
}
