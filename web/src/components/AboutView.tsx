import Link from 'next/link'
import type { SiteManifest } from '@/lib/site'

// True only in a build with the 2026-ward page, where one ward has its own address.
const NEW_WARDS = process.env.NEW_WARDS === '1'

export function AboutView({ manifest }: { manifest: SiteManifest }) {
  const wardHash = manifest.files['ward_estimates_2022.csv']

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
          It does not say which figure is closer. Where the model and Stats SA differ, two
          methods disagree.
        </li>
      </ul>

      <h2>Release</h2>
      <p>
        The release shown is {manifest.release_version}, written {manifest.written}.
        {wardHash ? (
          <>
            {' '}The SHA-256 of its ward table (CSV) is{' '}
            <code className="break-all font-mono text-caption">{wardHash}</code>.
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
          <strong>Code</strong> is under the MIT licence. The open source libraries this site is
          built with keep their own licences:{' '}
          <a className="link" href="/third-party-notices.txt">
            third-party notices
          </a>
          .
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
          <strong>Municipal Demarcation Board (MDB).</strong> The ward outlines on the map are
          simplified from MDB&rsquo;s 2020 ward boundaries. MDB is the producer and custodian of
          that data and has not endorsed this project. The outlines are under neither licence
          above and may not be sold or used commercially.{' '}
          <code className="font-mono text-caption">LICENSE-BOUNDARIES.md</code> in the repository
          has the terms.
        </li>
        {NEW_WARDS && (
          <li>
            <strong>The 2026-ward files.</strong> The carried figures are reworked from Stats
            SA&rsquo;s 2022 ward figures and stay under Stats SA&rsquo;s terms. The model columns
            are under the same Creative Commons licence as above. MDB&rsquo;s 2026 ward boundaries
            were used to make the files and are not in them.{' '}
            <code className="font-mono text-caption">LICENSE-NEW-WARDS.md</code> in the repository
            has the terms.
          </li>
        )}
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
        The site is built from the public release files: the ward table{manifest.municipal_published ? ', the municipal table' : ''} and the
        manifest, on the <Link href="/downloads/" className="link">downloads page</Link>. The{' '}
        <Link href="/map/" className="link">map</Link> also reads simplified ward outlines. They are
        not part of the release files.
        {NEW_WARDS && (
          <>
            {' '}The <Link href="/new-wards/" className="link">2026 wards</Link> page reads its own
            files, which are separate from this release.
          </>
        )}
      </p>

      <h2>Visitor statistics</h2>
      <p>
        This site counts page views with{' '}
        <a className="link" href="https://vercel.com/docs/analytics/privacy-policy">
          Vercel Web Analytics
        </a>
        , which uses no third-party cookies. It records the page, the time, the referring site, the
        approximate location, and the type of device and browser. To count visitors, Vercel makes a
        code from each request and discards it after 24 hours. The ward you pick is not sent.
        {NEW_WARDS && ' A shared link to one ward holds its code, which the host can see.'}
      </p>

      <h2>Author and contact</h2>
      <p>
        Ubayd Hattas is a first-year BSc student in Computer Science, Statistics and Data Science
        at the University of Cape Town. This is an independent project. It is not affiliated with
        Stats SA, the University of Cape Town or the Municipal Demarcation Board, and it is not an
        official statistic.
      </p>
      <p>
        The author&rsquo;s father is a director at Stats SA. He had no part in this project, and it uses
        only published data.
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
        .
      </p>
      <p className="text-caption text-muted">{manifest.disclaimer}</p>
    </div>
  )
}
