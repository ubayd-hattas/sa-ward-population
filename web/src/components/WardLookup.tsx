'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { PROVINCES, provinceName } from '@/lib/provinces'
import {
  MAX_LISTED,
  isWardIndex,
  searchWards,
  toWards,
  type Ward,
} from '@/lib/wards'
import { WardCard } from './WardCard'

type Load =
  | { state: 'loading' }
  | { state: 'error'; message: string }
  | { state: 'ready'; wards: Ward[] }

const HASH = /^#ward=(\d{8})$/

export function WardLookup() {
  const [load, setLoad] = useState<Load>({ state: 'loading' })
  const [attempt, setAttempt] = useState(0)
  const [query, setQuery] = useState('')
  const [province, setProvince] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const cardRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let cancelled = false
    fetch('/data/wards.json')
      .then((response) => {
        if (!response.ok) throw new Error(`The server answered ${response.status}.`)
        return response.json() as Promise<unknown>
      })
      .then((json) => {
        if (cancelled) return
        if (!isWardIndex(json)) throw new Error('The ward index is not in the expected shape.')
        setLoad({ state: 'ready', wards: toWards(json) })
      })
      .catch((error: Error) => {
        if (!cancelled) setLoad({ state: 'error', message: error.message })
      })
    return () => {
      cancelled = true
    }
  }, [attempt])

  useEffect(() => {
    const read = () => setSelectedId(HASH.exec(window.location.hash)?.[1] ?? null)
    read()
    window.addEventListener('hashchange', read)
    return () => window.removeEventListener('hashchange', read)
  }, [])

  const wards = load.state === 'ready' ? load.wards : null
  const selected = useMemo(
    () => (wards && selectedId ? (wards.find((w) => w.id === selectedId) ?? null) : null),
    [wards, selectedId],
  )
  const result = useMemo(
    () => (wards ? searchWards(wards, query, province) : { listed: [], total: 0 }),
    [wards, query, province],
  )

  // Move keyboard focus to the ward heading when a ward is chosen.
  useEffect(() => {
    if (selected) cardRef.current?.querySelector<HTMLElement>('h2')?.focus()
  }, [selected])

  const retry = useCallback(() => {
    setLoad({ state: 'loading' })
    setAttempt((n) => n + 1)
  }, [])

  const searching = query.trim() !== '' || province !== ''
  let status = ''
  if (load.state === 'ready' && searching) {
    status =
      result.total === 0
        ? ''
        : result.total > MAX_LISTED
          ? `${result.total} wards match. Showing the first ${MAX_LISTED}, in ward-code order.`
          : `${result.total} ${result.total === 1 ? 'ward matches' : 'wards match'}.`
  }

  return (
    <div>
      <form
        role="search"
        aria-label="Find a ward"
        onSubmit={(event) => event.preventDefault()}
        className="grid gap-4 sm:grid-cols-[1fr_14rem]"
      >
        <div>
          <label htmlFor="ward-query" className="block font-semibold">
            Ward code, municipality or place name
          </label>
          <input
            id="ward-query"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            autoComplete="off"
            disabled={load.state !== 'ready'}
            aria-describedby="ward-query-help"
            className="mt-1 min-h-[44px] w-full rounded border border-ink bg-paper px-3 disabled:opacity-60"
          />
          <p id="ward-query-help" className="mt-1 text-caption text-muted">
            For example 10101001, Matzikama or Cape Town. The release names municipalities, not
            suburbs or towns, so a place name matches the municipality it sits in.
          </p>
        </div>
        <div>
          <label htmlFor="ward-province" className="block font-semibold">
            Province
          </label>
          <select
            id="ward-province"
            value={province}
            onChange={(event) => setProvince(event.target.value)}
            disabled={load.state !== 'ready'}
            className="mt-1 min-h-[44px] w-full rounded border border-ink bg-paper px-3 disabled:opacity-60"
          >
            <option value="">All nine provinces</option>
            {PROVINCES.map((p) => (
              <option key={p.code} value={p.code}>
                {p.name}
              </option>
            ))}
          </select>
        </div>
      </form>

      <div role="status" aria-live="polite" className="mt-4 text-small">
        {load.state === 'loading' && 'Loading the ward list.'}
        {status}
      </div>

      {load.state === 'error' && (
        <div role="alert" className="mt-4 rounded border-2 border-bad px-4 py-3">
          <p className="font-semibold text-bad">The ward list did not load.</p>
          <p className="text-small">
            {load.message} Check your connection and try again. The same figures are in the
            downloads.
          </p>
          <button
            type="button"
            onClick={retry}
            className="mt-2 min-h-[44px] rounded border border-ink px-4 font-semibold hover:bg-subtle"
          >
            Try again
          </button>
        </div>
      )}

      {load.state === 'ready' && selectedId && !selected && (
        <p role="alert" className="mt-4 rounded border border-rule bg-subtle px-4 py-3 text-small">
          There is no ward with code {selectedId} in this release. Search for another.
        </p>
      )}

      {selected && (
        <div ref={cardRef} className="mt-6">
          <WardCard ward={selected} />
        </div>
      )}

      {load.state === 'ready' && !searching && !selected && (
        <p className="mt-6 rounded border border-rule bg-subtle px-4 py-3 text-small">
          Type a ward code or a municipality name, or pick a province, to list wards. The list
          shows who and where. The figures open when you choose a ward.
        </p>
      )}

      {load.state === 'ready' && searching && result.total === 0 && (
        <p className="mt-6 rounded border border-rule bg-subtle px-4 py-3 text-small">
          No ward matches. Check the spelling, try the first digits of the ward code, or search
          for the municipality name alone.
        </p>
      )}

      {result.listed.length > 0 && (
        <ul aria-label="Matching wards" className="mt-6 list-none space-y-0 divide-y divide-rule rounded border border-rule pl-0">
          {result.listed.map((ward) => (
            <li key={ward.id}>
              <a
                href={`#ward=${ward.id}`}
                aria-current={ward.id === selectedId ? 'true' : undefined}
                className="block min-h-[44px] px-3 py-2 hover:bg-subtle"
              >
                <span className="font-semibold tabular-nums">{ward.id}</span>
                <span className="text-small">
                  {' '}
                  Ward {ward.number}, {ward.municipalityName}, {provinceName(ward.province)}
                </span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
