'use client'

import { useSearchParams } from 'next/navigation'
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  NEW_WARDS_URL,
  hrefWithWard,
  municipalitiesByProvince,
  parseNewWards,
  wardFromSearch,
  wardsIn,
  type NewWards,
} from '@/lib/newWards'
import { provinceName } from '@/lib/provinces'
import { NewWardCard } from './NewWardCard'

export type Load =
  | { state: 'loading' }
  | { state: 'error'; message: string }
  | { state: 'ready'; data: NewWards }

export type Copied = 'no' | 'yes' | 'failed'

const FIELD = 'mt-1 min-h-[44px] w-full rounded border border-ink bg-paper px-3 disabled:opacity-60'
const BUTTON = 'min-h-[44px] rounded border border-ink px-4 font-semibold hover:bg-subtle'

interface ViewProps {
  load: Load
  /** The ward code in the address. */
  wardId: string | null
  /** The municipality picked while no ward is chosen. */
  picked: string
  copied: Copied
  /** The shareable address, shown when copying fails. */
  link: string
  onMunicipality: (code: string) => void
  onWard: (id: string | null) => void
  onCopy: () => void
  onRetry: () => void
}

/** Everything the page shows for one state, so each state can be tested without a browser. */
export function NewWardLookupView(props: ViewProps) {
  const { load, wardId, picked, copied, link } = props
  const data = load.state === 'ready' ? load.data : null
  const selected = data?.wards.find((w) => w.id === wardId) ?? null
  const municipality = selected?.municipality ?? picked
  const groups = useMemo(() => (data ? municipalitiesByProvince(data.wards) : []), [data])
  const wards = data && municipality ? wardsIn(data.wards, municipality) : []

  return (
    <div>
      <div className="nw-screen-only grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="new-municipality" className="block font-semibold">
            Municipality
          </label>
          <select
            id="new-municipality"
            value={municipality}
            onChange={(event) => props.onMunicipality(event.target.value)}
            disabled={!data}
            aria-describedby="new-municipality-help"
            className={FIELD}
          >
            <option value="">Choose a municipality</option>
            {groups.map((group) => (
              <optgroup key={group.province} label={provinceName(group.province)}>
                {group.municipalities.map(({ code, name }) => (
                  <option key={code} value={code}>
                    {name} ({code})
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
          <p id="new-municipality-help" className="mt-1 text-caption text-muted">
            Listed by name under each province, with the municipal code.
          </p>
        </div>
        <div>
          <label htmlFor="new-ward" className="block font-semibold">
            Ward number
          </label>
          <select
            id="new-ward"
            value={selected?.id ?? ''}
            onChange={(event) => props.onWard(event.target.value || null)}
            disabled={wards.length === 0}
            className={FIELD}
          >
            <option value="">Choose a ward</option>
            {wards.map((ward) => (
              <option key={ward.id} value={ward.id}>
                Ward {ward.number}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div role="status" aria-live="polite" className="nw-screen-only mt-4 text-small">
        {load.state === 'loading' && 'Loading the ward list.'}
        {selected && `Showing ward ${selected.number}, ${selected.municipalityName}.`}
      </div>

      {load.state === 'error' && (
        <div role="alert" className="mt-4 rounded border-2 border-bad px-4 py-3">
          <p className="font-semibold text-bad">The ward list did not load.</p>
          <p className="text-small">
            {load.message} Check your connection and try again. The same figures are in the
            download files.
          </p>
          <button type="button" onClick={props.onRetry} className={`mt-2 ${BUTTON}`}>
            Try again
          </button>
        </div>
      )}

      {data && wardId && !selected && (
        <p role="alert" className="mt-4 rounded border border-rule bg-subtle px-4 py-3 text-small">
          There is no 2026 ward with code {wardId.slice(0, 20)}. Choose a municipality and a ward
          number.
        </p>
      )}

      {data && !wardId && (
        <p className="nw-screen-only mt-4 rounded border border-rule bg-subtle px-4 py-3 text-small">
          Choose a municipality, then a ward number. No figure is shown until you do.
        </p>
      )}

      {data && selected && (
        <div className="mt-4">
          <div className="nw-screen-only mb-4">
            <button type="button" onClick={props.onCopy} className={BUTTON}>
              Copy link
            </button>
            <span role="status" aria-live="polite" className="ml-3 text-small">
              {copied === 'yes' && 'Link copied.'}
              {copied === 'failed' && (
                <span className="[overflow-wrap:anywhere]">
                  The link could not be copied. Copy it by hand: {link}
                </span>
              )}
            </span>
          </div>
          <NewWardCard
            ward={selected}
            weakProvinces={data.weakProvinces}
            smallWards={data.smallWards}
          />
        </div>
      )}
    </div>
  )
}

export function NewWardLookup() {
  // The address is the only record of the ward, so back, forward and the menu link all work.
  const wardId = wardFromSearch(useSearchParams().toString())
  const [load, setLoad] = useState<Load>({ state: 'loading' })
  const [attempt, setAttempt] = useState(0)
  const [picked, setPicked] = useState('')
  const [copy, setCopy] = useState<{ wardId: string | null; result: Copied } | null>(null)
  const [link, setLink] = useState('')

  useEffect(() => {
    let cancelled = false
    fetch(NEW_WARDS_URL)
      .then((response) => {
        if (!response.ok) throw new Error(`The server answered ${response.status}.`)
        return response.json() as Promise<unknown>
      })
      .then((json) => {
        if (cancelled) return
        const data = parseNewWards(json)
        if (!data) throw new Error('The ward list is not in the expected shape.')
        setLoad({ state: 'ready', data })
      })
      .catch((error: Error) => {
        if (!cancelled) setLoad({ state: 'error', message: error.message.replace(/[^.]$/, '$&.') })
      })
    return () => {
      cancelled = true
    }
  }, [attempt])

  // replaceState, not pushState: arrow keys in a closed list change the ward at every press.
  const show = useCallback((id: string | null) => {
    window.history.replaceState(null, '', hrefWithWard(window.location.href, id))
    setCopy(null)
  }, [])

  const chooseMunicipality = useCallback(
    (code: string) => {
      setPicked(code)
      show(null)
    },
    [show],
  )

  const chooseWard = useCallback(
    (id: string | null) => {
      // Keep the municipality picked when the ward list goes back to "Choose a ward".
      if (id === null && load.state === 'ready') {
        setPicked(load.data.wards.find((w) => w.id === wardId)?.municipality ?? '')
      }
      show(id)
    },
    [load, show, wardId],
  )

  const copyLink = useCallback(() => {
    const address = hrefWithWard(window.location.href, wardId)
    setLink(address)
    // navigator.clipboard is missing outside https, so the call itself can throw.
    Promise.resolve()
      .then(() => navigator.clipboard.writeText(address))
      .then(
        () => setCopy({ wardId, result: 'yes' }),
        () => setCopy({ wardId, result: 'failed' }),
      )
  }, [wardId])

  const retry = useCallback(() => {
    setLoad({ state: 'loading' })
    setAttempt((n) => n + 1)
  }, [])

  return (
    <NewWardLookupView
      load={load}
      wardId={wardId}
      picked={picked}
      copied={copy?.wardId === wardId ? copy.result : 'no'}
      link={link}
      onMunicipality={chooseMunicipality}
      onWard={chooseWard}
      onCopy={copyLink}
      onRetry={retry}
    />
  )
}
