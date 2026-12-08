'use client'

// The private ward map (task T5.4m, decision P11). It exists only in the private build and
// reads two files from the same origin: nothing else is requested. There is no basemap, no
// tile server and no font or sprite fetch: the style below has one background layer and the
// ward outlines are the only drawing.
import 'maplibre-gl/dist/maplibre-gl.css'
import type { GeoJSONSource, Map as MapLibreMap, MapLayerMouseEvent } from 'maplibre-gl'
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  INTERVAL_LABEL,
  MapDataError,
  NO_DATA_COLOUR,
  buildScale,
  collectionBounds,
  colouredCollection,
  differenceText,
  estimateText,
  intervalText,
  join,
  matchesFilter,
  boundsOf,
  parseEstimates,
  parseOutlines,
  parseResiduals,
  residualText,
  statssaText,
  type ColourMode,
  type EstimatesFile,
  type Joined,
  type WardRecord,
} from '@/lib/privateMap'

const DATA_FOLDER = '/private-map'
// Copied beside the build by scripts/private-map-lib.mjs: MapLibre's drawing worker, same origin.
const WORKER_URL = '/map-worker/maplibre-gl-worker.mjs'
const BANNER = 'Private view: contains MDB ward geometry, do not publish or share'

type Load =
  | { state: 'loading' }
  | { state: 'failed'; message: string }
  | { state: 'ready'; estimates: EstimatesFile; joined: Joined }

// The residual layer is optional: it exists only when `wardpop evaluate` ran before the export.
async function fetchOptionalJson(name: string): Promise<unknown> {
  const response = await fetch(`${DATA_FOLDER}/${name}`, { cache: 'no-store' })
  if (response.status === 404) return null
  if (!response.ok) throw new MapDataError(`${name} answered ${response.status}`)
  return response.json()
}

async function fetchJson(name: string): Promise<unknown> {
  const response = await fetch(`${DATA_FOLDER}/${name}`, { cache: 'no-store' })
  if (!response.ok) throw new MapDataError(`${name} answered ${response.status}`)
  return response.json()
}

export function PrivateMap() {
  const [load, setLoad] = useState<Load>({ state: 'loading' })
  const [mode, setMode] = useState<ColourMode>('difference')
  const [selected, setSelected] = useState<string | null>(null)
  const [hovered, setHovered] = useState<{ code: string; x: number; y: number } | null>(null)
  const [mapProblem, setMapProblem] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const container = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<MapLibreMap | null>(null)

  useEffect(() => {
    let cancelled = false
    Promise.all([
      fetchJson('wards_wc_simplified.geojson'),
      fetchJson('ward_estimates.json'),
      fetchOptionalJson('ward_residuals.json'),
    ])
      .then(([outlines, estimates, residuals]) => {
        if (cancelled) return
        const parsedEstimates = parseEstimates(estimates)
        setLoad({
          state: 'ready',
          estimates: parsedEstimates,
          joined: join(
            parseOutlines(outlines),
            parsedEstimates,
            residuals === null ? null : parseResiduals(residuals),
          ),
        })
      })
      .catch((error: unknown) => {
        if (cancelled) return
        const reason = error instanceof Error ? error.message : 'unknown problem'
        setLoad({ state: 'failed', message: reason })
      })
    return () => {
      cancelled = true
    }
  }, [])

  const joined = load.state === 'ready' ? load.joined : null
  const scale = useMemo(() => (joined ? buildScale(mode, joined) : null), [joined, mode])
  const coloured = useMemo(
    () => (joined && scale ? colouredCollection(joined, scale) : null),
    [joined, scale],
  )
  const colouredRef = useRef(coloured)
  const selectedRef = useRef(selected)

  useEffect(() => {
    colouredRef.current = coloured
    const source = mapRef.current?.getSource('wards') as GeoJSONSource | undefined
    if (source && coloured) source.setData(coloured as unknown as GeoJSON.FeatureCollection)
  }, [coloured])

  useEffect(() => {
    selectedRef.current = selected
    const map = mapRef.current
    if (map?.getLayer('ward-selected')) {
      map.setFilter('ward-selected', ['==', ['get', 'ward_id'], selected ?? ''])
    }
  }, [selected])

  // Start the map once, when the data has arrived.
  const ready = joined !== null
  useEffect(() => {
    const start = colouredRef.current
    const element = container.current
    if (!ready || !start || !element) return
    let cancelled = false
    let map: MapLibreMap | null = null
    void import('maplibre-gl')
      .then(({ Map: MapClass, setWorkerUrl }) => {
        if (cancelled) return
        setWorkerUrl(WORKER_URL)
        map = new MapClass({
          container: element,
          style: {
            version: 8,
            sources: {},
            layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#f2f0ea' } }],
          },
          bounds: collectionBounds(start),
          fitBoundsOptions: { padding: 24 },
          attributionControl: false,
          dragRotate: false,
          pitchWithRotate: false,
          fadeDuration: 0,
        })
        map.touchZoomRotate.disableRotation()
        map.on('load', () => {
          if (!map) return
          map.addSource('wards', {
            type: 'geojson',
            data: (colouredRef.current ?? start) as unknown as GeoJSON.FeatureCollection,
          })
          map.addLayer({
            id: 'wards-fill',
            type: 'fill',
            source: 'wards',
            paint: { 'fill-color': ['get', 'fill'], 'fill-opacity': 1 },
          })
          map.addLayer({
            id: 'wards-line',
            type: 'line',
            source: 'wards',
            paint: { 'line-color': '#595853', 'line-width': 0.6 },
          })
          map.addLayer({
            id: 'ward-selected',
            type: 'line',
            source: 'wards',
            filter: ['==', ['get', 'ward_id'], selectedRef.current ?? ''],
            paint: { 'line-color': '#1b1b19', 'line-width': 3 },
          })
        })
        map.on('mousemove', 'wards-fill', (event: MapLayerMouseEvent) => {
          const code = event.features?.[0]?.properties?.ward_id
          if (typeof code === 'string') setHovered({ code, x: event.point.x, y: event.point.y })
        })
        map.on('mouseleave', 'wards-fill', () => setHovered(null))
        map.on('click', 'wards-fill', (event: MapLayerMouseEvent) => {
          const code = event.features?.[0]?.properties?.ward_id
          if (typeof code === 'string') setSelected(code)
        })
        map.on('error', (event) => setMapProblem(event.error?.message ?? 'the map reported a problem'))
        mapRef.current = map
      })
      .catch((error: unknown) => {
        const reason = error instanceof Error ? error.message : 'unknown problem'
        setMapProblem(reason)
      })
    return () => {
      cancelled = true
      map?.remove()
      mapRef.current = null
    }
  }, [ready])

  const selectWard = (code: string) => {
    setSelected(code)
    const feature = joined?.collection.features.find((f) => f.properties.ward_id === code)
    if (feature && mapRef.current) {
      const [west, south, east, north] = boundsOf(feature)
      mapRef.current.fitBounds([west, south, east, north], { padding: 60, maxZoom: 13, animate: false })
    }
  }

  if (load.state === 'loading') {
    return (
      <div>
        <Banner />
        <p role="status" className="mt-6">
          Loading the ward outlines and estimates from this computer.
        </p>
      </div>
    )
  }
  if (load.state === 'failed') {
    return (
      <div>
        <Banner />
        <p role="alert" className="mt-6 rounded border-2 border-bad px-4 py-3 text-bad">
          The map data could not be loaded ({load.message}). Build it with{' '}
          <code>npm run build:private</code> after{' '}
          <code>uv run wardpop export --pilot --with-private-map</code>, and open it with{' '}
          <code>npm run serve:private</code>.
        </p>
      </div>
    )
  }

  const { estimates, joined: data } = load
  const hasResiduals = data.residuals.size > 0
  const wards = estimates.wards.filter((ward) => matchesFilter(ward, query))
  const shown = selected ? data.byCode.get(selected) : undefined
  const hover = hovered ? data.byCode.get(hovered.code) : undefined

  return (
    <div>
      <Banner />
      <div className="mt-4 space-y-2">
        <p className="text-small">{estimates.pilot_notice}</p>
        <p className="text-small font-semibold">{estimates.disclaimer}</p>
      </div>

      <fieldset className="mt-6">
        <legend className="mb-2 text-small font-semibold">Colour the wards by</legend>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <label className="inline-flex min-h-[44px] items-center gap-2 text-small">
            <input
              type="radio"
              name="colour-mode"
              checked={mode === 'difference'}
              onChange={() => setMode('difference')}
            />
            Model estimate compared with the Stats SA figure
          </label>
          <label className="inline-flex min-h-[44px] items-center gap-2 text-small">
            <input
              type="radio"
              name="colour-mode"
              checked={mode === 'density'}
              onChange={() => setMode('density')}
            />
            Model estimate per km2
          </label>
          {hasResiduals && (
            <label className="inline-flex min-h-[44px] items-center gap-2 text-small">
              <input
                type="radio"
                name="colour-mode"
                checked={mode === 'residual'}
                onChange={() => setMode('residual')}
              />
              National model, held-out log error
            </label>
          )}
        </div>
      </fieldset>

      <div className="relative mt-4">
        <div
          ref={container}
          role="img"
          aria-label="Choropleth map of the pilot wards. The ward table below holds the same figures."
          className="h-[420px] w-full rounded border border-rule sm:h-[540px]"
        />
        {mapProblem && (
          <p role="alert" className="mt-2 text-small text-bad">
            The map could not draw ({mapProblem}). The table below still works.
          </p>
        )}
        {hover && hovered && (
          <div
            aria-hidden="true"
            data-ward-tooltip
            className="pointer-events-none absolute z-10 max-w-xs rounded border border-ink bg-paper p-3 text-caption shadow"
            style={{ left: Math.min(hovered.x + 12, 520), top: hovered.y + 12 }}
          >
            <WardFigures ward={hover} logError={data.residuals.get(hover.ward_code)} />
          </div>
        )}
      </div>

      <section aria-label="Legend" className="mt-4">
        <h2 className="text-small font-semibold">
          {mode === 'difference'
            ? "Model estimate compared with Stats SA's ward-level estimate"
            : mode === 'residual'
              ? "National model, held-out estimate compared with Stats SA's ward-level estimate"
              : 'Model estimate per km2 (five groups of equal size)'}
        </h2>
        <ul className="mt-2 space-y-1">
          {scale?.classes.map((item) => (
            <li key={item.label} className="flex items-center gap-2 text-caption">
              <span
                aria-hidden="true"
                className="inline-block h-4 w-6 border border-ink"
                style={{ backgroundColor: item.colour }}
              />
              {item.label}
            </li>
          ))}
          <li className="flex items-center gap-2 text-caption">
            <span
              aria-hidden="true"
              className="inline-block h-4 w-6 border border-ink"
              style={{ backgroundColor: NO_DATA_COLOUR }}
            />
            No figure to compare
          </li>
        </ul>
        {data.unmatched > 0 && (
          <p className="mt-2 text-caption text-bad">
            {data.unmatched} outlines have no ward record and are drawn grey.
          </p>
        )}
        <p className="mt-2 text-caption text-muted">
          A difference shows two methods disagree. It does not show which figure is closer. Outlines
          are simplified and are not a boundary product.
        </p>
      </section>

      <section aria-live="polite" aria-label="Selected ward" className="mt-6 rounded border border-rule bg-subtle p-4">
        {shown ? (
          <>
            <h2 className="font-display text-h3">Selected ward</h2>
            <WardFigures ward={shown} logError={data.residuals.get(shown.ward_code)} />
          </>
        ) : (
          <p className="text-small">
            Select a ward on the map, or choose one from the table below, to see its figures.
          </p>
        )}
      </section>

      <section aria-labelledby="ward-table-heading" className="mt-8">
        <h2 id="ward-table-heading" className="font-display text-h2">
          All pilot wards
        </h2>
        <p className="mt-1 text-small text-muted">
          The same figures as the map, in ward code order. The list is not ranked.{' '}
          {estimates.statssa_source}
        </p>
        <label className="mt-3 block text-small">
          <span className="font-semibold">Filter by municipality, ward number or ward code</span>
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            className="mt-1 block min-h-[44px] w-full max-w-sm rounded border border-ink bg-paper px-3"
          />
        </label>
        <p role="status" className="mt-2 text-caption text-muted">
          Showing {wards.length} of {estimates.wards.length} wards.
        </p>
        <div
          tabIndex={0}
          role="region"
          aria-label="Ward table, scrolls sideways on a small screen"
          className="mt-2 max-h-[480px] overflow-auto rounded border border-rule"
        >
          <table className="w-full min-w-[720px] border-collapse text-caption">
            <caption className="sr-only">
              Pilot wards with the model estimate, its {INTERVAL_LABEL}, the Stats SA figure and the
              difference
            </caption>
            <thead className="sticky top-0 bg-subtle">
              <tr>
                <th scope="col" className="px-2 py-2 text-left">Ward</th>
                <th scope="col" className="px-2 py-2 text-left">Ward code</th>
                <th scope="col" className="px-2 py-2 text-right">Model estimate</th>
                <th scope="col" className="px-2 py-2 text-right">{INTERVAL_LABEL}</th>
                <th scope="col" className="px-2 py-2 text-right">Stats SA figure</th>
                <th scope="col" className="px-2 py-2 text-right">Estimate minus Stats SA figure</th>
              </tr>
            </thead>
            <tbody>
              {wards.map((ward) => (
                <tr
                  key={ward.ward_code}
                  className={`border-t border-rule ${ward.ward_code === selected ? 'bg-subtle' : ''}`}
                >
                  <th scope="row" className="px-2 py-1 text-left font-normal">
                    <button
                      type="button"
                      onClick={() => selectWard(ward.ward_code)}
                      aria-pressed={ward.ward_code === selected}
                      className="min-h-[44px] text-left underline underline-offset-2"
                    >
                      Ward {ward.ward_number}, {ward.municipality_name}
                    </button>
                  </th>
                  <td className="px-2 py-1">{ward.ward_code}</td>
                  <td className="px-2 py-1 text-right">{estimateText(ward)}</td>
                  <td className="px-2 py-1 text-right">{intervalText(ward)}</td>
                  <td className="px-2 py-1 text-right">{statssaText(ward)}</td>
                  <td className="px-2 py-1 text-right">{differenceText(ward)}</td>
                </tr>
              ))}
              {wards.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-2 py-4">
                    No ward matches that filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

function Banner() {
  return (
    <p
      role="note"
      data-private-banner
      className="rounded border-4 border-bad bg-bad px-4 py-3 text-center text-body font-bold text-paper"
    >
      {BANNER}
    </p>
  )
}

/** One ward's figures. The estimate and the Stats SA figure are labelled apart (W1, W2). */
function WardFigures({ ward, logError }: { ward: WardRecord; logError?: number }) {
  return (
    <dl className="space-y-1 text-caption">
      <div>
        <dt className="font-semibold">
          Ward {ward.ward_number}, {ward.municipality_name} (code {ward.ward_code})
        </dt>
      </div>
      <div>
        <dt className="inline font-semibold">Model estimate, 2022: </dt>
        <dd className="inline">
          {estimateText(ward)} ({INTERVAL_LABEL} {intervalText(ward)})
        </dd>
      </div>
      <div>
        <dt className="inline font-semibold">Stats SA ward-level estimate, 2022: </dt>
        <dd className="inline">{statssaText(ward)}</dd>
      </div>
      <div>
        <dt className="inline font-semibold">Estimate minus Stats SA figure: </dt>
        <dd className="inline">{differenceText(ward)}</dd>
      </div>
      {logError !== undefined && (
        <div>
          <dt className="inline font-semibold">National model, held out, minus Stats SA figure: </dt>
          <dd className="inline">{residualText(logError)}</dd>
        </div>
      )}
      <div className="text-muted">Two methods differ here. This does not show which is closer.</div>
    </dl>
  )
}
