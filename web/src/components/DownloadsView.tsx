import Link from 'next/link'
import { downloadUrl, filesFor } from '@/lib/downloads'
import { RELEASE_REPO } from '@/lib/figures'
import type { SiteManifest } from '@/lib/site'

export function DownloadsView({ manifest }: { manifest: SiteManifest }) {
  const files = filesFor(manifest.municipal_published)
  const version = manifest.release_version

  return (
    <div className="prose-page">
      <h1 className="font-display text-h1">Downloads</h1>
      <p className="mt-4 text-lede">
        The release files, as published on GitHub under release {version}. They hold every
        estimate on this site for the 2020 wards and the municipalities, with the same intervals. The people per km²
        figures on the map also use ward areas, which are not in the release files.
      </p>
      <ul>
        <li>
          Model columns are under CC BY-NC 4.0: free to use and share with credit, but not
          commercially. Stats SA&rsquo;s figures (
          <code className="font-mono text-caption">reference_population</code>, and{' '}
          <code className="font-mono text-caption">difference_pct</code>, which is computed from
          it) stay under Stats SA&rsquo;s terms. Read <code className="font-mono text-caption">LICENSE-DATA.md</code>{' '}
          before reusing them.
        </li>
        <li>
          Each estimate is a model estimate with a 90% interval: the{' '}
          <code className="font-mono text-caption">interval_low</code> and{' '}
          <code className="font-mono text-caption">interval_high</code> columns.
        </li>
        {!manifest.municipal_published && (
          <li data-municipal-withheld>
            The municipal files are withheld in this release, so they are not listed here.
          </li>
        )}
      </ul>

      <div
        tabIndex={0}
        role="region"
        aria-label="Release files (scrollable)"
        className="my-6 overflow-x-auto rounded border border-rule"
      >
        <table className="w-full min-w-[40rem] border-collapse text-left text-small">
          <caption className="bg-subtle px-3 py-2 text-left font-semibold">
            Release {version}: public files
          </caption>
          <thead>
            <tr>
              <th scope="col" className="border-t border-rule px-3 py-2 font-semibold">File</th>
              <th scope="col" className="border-t border-rule px-3 py-2 font-semibold">What it holds</th>
              <th scope="col" className="border-t border-rule px-3 py-2 font-semibold">SHA-256</th>
            </tr>
          </thead>
          <tbody>
            {files.map((file) => {
              const hash = manifest.files[file.name]
              return (
                <tr key={file.name}>
                  <th scope="row" className="border-t border-rule px-3 py-2 align-top font-semibold">
                    <a className="link [overflow-wrap:anywhere]" href={downloadUrl(version, file.name)}>
                      {file.name}
                    </a>
                  </th>
                  <td className="border-t border-rule px-3 py-2 align-top">{file.what}</td>
                  <td className="border-t border-rule px-3 py-2 align-top">
                    {hash ? (
                      <code className="break-all font-mono text-caption">{hash}</code>
                    ) : (
                      file.name === 'manifest.json' ? 'Lists the hashes of the other files' : 'Not listed in the manifest'
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {process.env.NEW_WARDS === '1' && (
        <>
          <h2>Files for the 2026 wards</h2>
          <p>
            These are a separate set with their own version and terms. Download them from the{' '}
            <Link href="/new-wards/" className="link">
              2026 wards page
            </Link>
            .
          </p>
        </>
      )}

      <h2>Per-ward files</h2>
      <p>
        The pipeline also writes one small JSON file per ward. They carry the same figures as the
        ward table, so they are not published with the files above. The{' '}
        <a className="link" href={RELEASE_REPO}>
          project repository
        </a>{' '}
        describes them.
      </p>
      <p className="text-caption text-muted">
        {process.env.NEW_WARDS === '1'
          ? 'The release files are hosted on GitHub. The 2026-ward files are on this site.'
          : 'The files are hosted on GitHub, not on this site.'}
      </p>
    </div>
  )
}
