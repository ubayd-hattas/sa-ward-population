'use client'

import { useId, useMemo, useState } from 'react'
import { count } from '@/lib/format'
import {
  filterMunicipalities,
  sortMunicipalities,
  type MunicipalityRow,
  type SortKey,
} from '@/lib/municipalities'

const th = 'border-t border-rule px-3 py-2 align-bottom font-semibold'
const td = 'border-t border-rule px-3 py-2 align-top tabular-nums'

/**
 * The municipal table. It sorts by code or by name only, and it has no difference column and no
 * marker for rows where Stats SA's figure falls outside the interval (decisions W3, W16).
 */
export function MunicipalityTable({ rows }: { rows: MunicipalityRow[] }) {
  const [sort, setSort] = useState<SortKey>('code')
  const [query, setQuery] = useState('')
  const queryId = useId()
  const captionId = useId()
  const shown = useMemo(
    () => sortMunicipalities(filterMunicipalities(rows, query), sort),
    [rows, query, sort],
  )
  const sortButton = (key: SortKey, label: string) => (
    <button
      type="button"
      onClick={() => setSort(key)}
      aria-pressed={sort === key}
      className={`min-h-[44px] rounded border px-3 text-small ${
        sort === key ? 'border-ink bg-ink text-paper' : 'border-muted hover:bg-subtle'
      }`}
    >
      {label}
    </button>
  )

  return (
    <div>
      <div className="flex flex-wrap items-end gap-4">
        <div className="min-w-[14rem] flex-1">
          <label htmlFor={queryId} className="block font-semibold">
            Filter by name or code
          </label>
          <input
            id={queryId}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            autoComplete="off"
            className="mt-1 min-h-[44px] w-full rounded border border-ink bg-paper px-3"
          />
        </div>
        <div role="group" aria-label="Sort the table by" className="flex items-center gap-2">
          <span className="text-small">Sort by</span>
          {sortButton('code', 'Code')}
          {sortButton('name', 'Name')}
        </div>
      </div>

      <p role="status" aria-live="polite" className="mt-3 text-small">
        {shown.length === rows.length
          ? `${count(rows.length)} municipalities.`
          : `${count(shown.length)} of ${count(rows.length)} municipalities.`}
      </p>

      {shown.length === 0 ? (
        <p className="mt-4 rounded border border-rule bg-subtle px-4 py-3 text-small">
          No municipality matches. Clear the filter to see all of them.
        </p>
      ) : (
        <>
        {/* The caption sits outside the scrolling region: inside it, the caption is as wide as the
            table and its text runs off the edge of a 375 px screen. */}
        <p id={captionId} className="mt-4 rounded bg-subtle px-3 py-2 text-small font-semibold">
          Municipal model estimates for 2022, each with its 90% interval, beside Stats SA&rsquo;s
          figure
        </p>
        <div
          tabIndex={0}
          role="region"
          aria-label="Municipal model estimates beside Stats SA figures (scrollable)"
          className="mt-2 overflow-x-auto rounded border border-rule"
        >
          <table
            aria-labelledby={captionId}
            className="w-full min-w-[44rem] border-collapse text-left text-small"
          >
            <thead>
              <tr>
                <th scope="col" className={th}>Code</th>
                <th scope="col" className={th}>Municipality</th>
                <th scope="col" className={th}>Model estimate</th>
                <th scope="col" className={th}>Model 90% interval</th>
                <th scope="col" className={th}>Stats SA figure (reference)</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <tr key={row.code}>
                  <th scope="row" className={`${td} font-semibold`}>{row.code}</th>
                  <td className="border-t border-rule px-3 py-2 align-top">{row.name}</td>
                  <td className={td}>{count(row.estimate)}</td>
                  <td className={td}>
                    {count(row.low)} to {count(row.high)}
                  </td>
                  <td className={td}>{count(row.reference)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        </>
      )}
    </div>
  )
}
