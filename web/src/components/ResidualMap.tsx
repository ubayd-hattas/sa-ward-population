'use client'

// The private log error view (decisions M25, P18, P25). It is the public map with one more
// colour view, read from a file that exists only in the private build. Never deployed.
import { useEffect, useMemo, useState } from 'react'
import { parseResiduals, residualScale, residualText } from '@/lib/residuals'
import { WardMap, type ExtraView } from './WardMap'

const RESIDUALS_URL = '/private-map/ward_residuals.json'
const BANNER = 'Private view: per-ward log errors, do not publish or share'

type Load =
  | { state: 'loading' }
  | { state: 'failed'; message: string }
  | { state: 'ready'; residuals: Map<string, number> }

export function ResidualMap() {
  const [load, setLoad] = useState<Load>({ state: 'loading' })

  useEffect(() => {
    let cancelled = false
    fetch(RESIDUALS_URL, { cache: 'no-store' })
      .then((response) => {
        if (!response.ok) throw new Error(`${RESIDUALS_URL} answered ${response.status}`)
        return response.json() as Promise<unknown>
      })
      .then((json) => {
        const residuals = new Map(parseResiduals(json).wards.map((w) => [w.ward_code, w.log_error]))
        if (!cancelled) setLoad({ state: 'ready', residuals })
      })
      .catch((error: Error) => {
        if (!cancelled) setLoad({ state: 'failed', message: error.message })
      })
    return () => {
      cancelled = true
    }
  }, [])

  const extraView = useMemo<ExtraView | null>(
    () =>
      load.state === 'ready'
        ? {
            label: 'Held-out log error of the national model (private)',
            heading: "Held-out (out-of-fold) model estimate compared with Stats SA's ward-level estimate",
            note: 'Every published estimate is a held-out prediction, so this view matches the difference view. It adds the log error itself.',
            scale: residualScale(load.residuals),
            wardNote: (id) =>
              `Held-out log error of the national model for this ward: ${residualText(load.residuals.get(id))}.`,
          }
        : null,
    [load],
  )

  return (
    <div>
      <p
        role="note"
        data-private-banner
        className="mb-6 rounded border-4 border-bad bg-bad px-4 py-3 text-center text-body font-bold text-paper"
      >
        {BANNER}
      </p>
      {load.state === 'loading' && <p role="status">Loading the log errors from this computer.</p>}
      {load.state === 'failed' && (
        <p role="alert" className="rounded border-2 border-bad px-4 py-3 text-bad">
          The log errors could not be loaded ({load.message}). Make them with{' '}
          <code>uv run python -m wardpop.ingest.outlines</code>, then run{' '}
          <code>npm run build:private</code> and <code>npm run serve:private</code>.
        </p>
      )}
      {extraView && <WardMap extraView={extraView} />}
    </div>
  )
}
