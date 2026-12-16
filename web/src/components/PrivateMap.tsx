'use client'

// The private ward map (tasks T5.4m and G9, decisions L2, W12, P11). It exists only in the
// private build. It reads files from the same origin and nothing else: the site's own ward
// index, one outline file per province, and the residuals. There is no basemap, no tile server
// and no font or sprite fetch: the style below has one background layer and the ward outlines
// are the only drawing.
import 'maplibre-gl/dist/maplibre-gl.css'
import type { GeoJSONSource, Map as MapLibreMap, MapLayerMouseEvent } from 'maplibre-gl'
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  MDB_CREDIT_PROVISIONAL,
  MapDataError,
  NO_DATA_COLOUR,
  boundsOf,
  buildScale,
  colouredCollection,
  parseIndex,
  parseOutlines,
  parseResiduals,
  residualText,
  undrawn,
  unionBounds,
  type Bounds,
  type ColourMode,
  type OutlineCollection,
  type OutlineFeature,
  type OutlineIndex,
} from '@/lib/privateMap'
import { PROVINCES, provinceName } from '@/lib/provinces'
import { MAX_LISTED, isWardIndex, searchWards, toWards, type Ward } from '@/lib/wards'
import { WardCard } from './WardCard'

const DATA_FOLDER = '/private-map'
// Copied beside the build by scripts/private-map-lib.mjs: MapLibre's drawing worker, same origin.
const WORKER_URL = '/map-worker/maplibre-gl-worker.mjs'
const BANNER = 'Private view: contains MDB ward geometry, do not publish or share'
const ZOOM_BUTTON_CSS = '.maplibregl-ctrl-group button{width:44px;height:44px}'
const MAP_LABEL =
  "Map of South Africa's wards, coloured by the model estimate compared with Stats SA's ward-level estimate. The ward search beside it reaches every ward and its figures."

interface Loaded {
  wards: Ward[]
  byId: Map<string, Ward>
  index: OutlineIndex
  /** The province files that loaded, in the index's order. */
  collections: OutlineCollection[]
  featureById: Map<string, OutlineFeature>
  /** Provinces whose file did not load. Their wards are listed but not drawn. */
  failed: string[]
  /** Log error per ward id. Empty when the residuals file was not built. */
  residuals: Map<string, number>
}

type Load = { state: 'loading' } | { state: 'failed'; message: string } | { state: 'ready'; data: Loaded }

async function fetchJson(url: string): Promise<unknown> {
  const response = await fetch(url, { cache: 'no-store' })
  if (!response.ok) throw new MapDataError(`${url} answered ${response.status}`)
  return response.json()
}

// The residual layer is optional: it exists only when the outline script found the errors.
async function fetchOptionalJson(url: string): Promise<unknown> {
  const response = await fetch(url, { cache: 'no-store' })
  if (response.status === 404) return null
  if (!response.ok) throw new MapDataError(`${url} answered ${response.status}`)
  return response.json()
}

async function loadAll(): Promise<Loaded> {
  const [wardJson, indexJson, residualJson] = await Promise.all([
    fetchJson('/data/wards.json'),
    fetchJson(`${DATA_FOLDER}/outlines/index.json`),
    fetchOptionalJson(`${DATA_FOLDER}/ward_residuals.json`),
  ])
  if (!isWardIndex(wardJson)) throw new MapDataError('the ward index is not in the expected shape')
  const wards = toWards(wardJson)
  const index = parseIndex(indexJson)
  // One static file per province, all fetched at once.
  const settled = await Promise.allSettled(
    index.provinces.map((entry) =>
      fetchJson(`${DATA_FOLDER}/outlines/${entry.file}`).then(parseOutlines),
    ),
  )
  const collections: OutlineCollection[] = []
  const failed: string[] = []
  settled.forEach((result, i) => {
    const code = index.provinces[i]?.province ?? '?'
    if (result.status === 'fulfilled') collections.push(result.value)
    else failed.push(code)
  })
  if (collections.length === 0) throw new MapDataError('no province outline file could be read')
  const residuals = new Map(
    residualJson === null ? [] : parseResiduals(residualJson).wards.map((w) => [w.ward_code, w.log_error]),
  )
  return {
    wards,
    byId: new Map(wards.map((ward) => [ward.id, ward])),
    index,
    collections,
    featureById: new Map(
      collections.flatMap((c) => c.features.map((f): [string, OutlineFeature] => [f.properties.ward_id, f])),
    ),
    failed,
    residuals,
  }
}

export function PrivateMap() {
  const [load, setLoad] = useState<Load>({ state: 'loading' })
  const [attempt, setAttempt] = useState(0)
  const [mode, setMode] = useState<ColourMode>('difference')
  const [selected, setSelected] = useState<string | null>(null)
  const [mapProblem, setMapProblem] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [province, setProvince] = useState('')
  const container = useRef<HTMLDivElement | null>(null)
  const panel = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<MapLibreMap | null>(null)

  useEffect(() => {
    let cancelled = false
    loadAll()
      .then((data) => {
        if (!cancelled) setLoad({ state: 'ready', data })
      })
      .catch((error: unknown) => {
        if (cancelled) return
        const reason = error instanceof Error ? error.message : 'unknown problem'
        setLoad({ state: 'failed', message: reason })
      })
    return () => {
      cancelled = true
    }
  }, [attempt])

  const retry = () => {
    setLoad({ state: 'loading' })
    setAttempt((n) => n + 1)
  }

  const data = load.state === 'ready' ? load.data : null
  const scale = useMemo(
    () => (data ? buildScale(mode, data.byId, data.residuals) : null),
    [data, mode],
  )
  const coloured = useMemo(
    () => (data && scale ? colouredCollection(data.collections, scale) : null),
    [data, scale],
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

  // Move keyboard focus to the ward heading when a ward is chosen, so the panel is announced
  // and, on a phone where it sits below the map, brought into view.
  useEffect(() => {
    if (selected) panel.current?.querySelector<HTMLElement>('h2')?.focus()
  }, [selected])

  const allBounds = useMemo(
    () => (data ? unionBounds(data.index.provinces.map((p) => p.bounds)) : null),
    [data],
  )

  // Start the map once, when the data has arrived.
  const ready = data !== null
  useEffect(() => {
    const start = colouredRef.current
    const element = container.current
    const bounds = allBounds
    if (!ready || !start || !element || !bounds) return
    let cancelled = false
    let map: MapLibreMap | null = null
    void import('maplibre-gl')
      .then(({ Map: MapClass, NavigationControl, setWorkerUrl }) => {
        if (cancelled) return
        setWorkerUrl(WORKER_URL)
        map = new MapClass({
          container: element,
          style: {
            version: 8,
            sources: {},
            // A blue-grey, so the near-white "within 10%" and grey "no data" classes both stand out from it.
            layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#bccbd5' } }],
          },
          bounds,
          fitBoundsOptions: { padding: 24 },
          attributionControl: false,
          dragRotate: false,
          pitchWithRotate: false,
          fadeDuration: 0,
          // MapLibre labels its canvas with this text, so it is the map's accessible name.
          locale: { 'Map.Title': MAP_LABEL },
        })
        map.addControl(new NavigationControl({ showCompass: false }), 'top-right')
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
            paint: {
              'line-color': '#4a4944',
              'line-width': ['interpolate', ['linear'], ['zoom'], 4, 0.5, 10, 1],
            },
          })
          map.addLayer({
            id: 'ward-selected',
            type: 'line',
            source: 'wards',
            filter: ['==', ['get', 'ward_id'], selectedRef.current ?? ''],
            paint: { 'line-color': '#1b1b19', 'line-width': 3 },
          })
        })
        map.on('mouseenter', 'wards-fill', () => {
          if (map) map.getCanvas().style.cursor = 'pointer'
        })
        map.on('mouseleave', 'wards-fill', () => {
          if (map) map.getCanvas().style.cursor = ''
        })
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
  }, [ready, allBounds])

  const fit = (box: Bounds, padding: number, maxZoom?: number) => {
    mapRef.current?.fitBounds(box, { padding, animate: false, ...(maxZoom ? { maxZoom } : {}) })
  }

  const chooseProvince = (code: string) => {
    setProvince(code)
    const entry = data?.index.provinces.find((p) => p.province === code)
    const box = entry?.bounds ?? allBounds
    if (box) fit(box, 24)
  }

  const selectWard = (id: string) => {
    setSelected(id)
    const feature = data?.featureById.get(id)
    if (feature) fit(boundsOf(feature), 60, 13)
  }

  const result = useMemo(
    () => (data ? searchWards(data.wards, query, province) : { listed: [], total: 0 }),
    [data, query, province],
  )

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
          The map data could not be loaded ({load.message}). Make the outline files with{' '}
          <code>uv run python -m wardpop.ingest.outlines</code>, build with{' '}
          <code>npm run build:private</code> and open it with <code>npm run serve:private</code>.
        </p>
        <button
          type="button"
          onClick={retry}
          className="mt-3 min-h-[44px] rounded border border-ink px-4"
        >
          Try again
        </button>
      </div>
    )
  }

  const { data: loaded } = load
  const hasResiduals = loaded.residuals.size > 0
  const shown = selected ? loaded.byId.get(selected) : undefined
  const notDrawn = undrawn(loaded.wards, loaded.collections)

  return (
    <div>
      <Banner />
      <div className="mt-4 space-y-2">
        <p className="text-small">
          Model estimates of 2022 population for {loaded.wards.length.toLocaleString('en-ZA')} wards on
          the 2020 boundaries, coloured by how each estimate compares with Stats SA&apos;s ward-level
          estimate. Choose a ward on the map, or search for it, to see its estimate with its 90% interval.
        </p>
        <p className="text-small">
          Wards are listed in ward code order. Nothing on this page is ranked, and the colour key shows
          no counts.
        </p>
      </div>

      <div className="mt-6 lg:grid lg:grid-cols-[minmax(0,1fr)_380px] lg:gap-8">
        <div className="lg:sticky lg:top-4 lg:col-start-1 lg:row-start-1 lg:self-start">
          {/* Zoom buttons at a 44px touch size; kept here so the public build carries no map CSS. */}
          <style>{ZOOM_BUTTON_CSS}</style>
          <div
            ref={container}
            className="h-[420px] w-full rounded border border-rule sm:h-[540px] lg:h-[520px]"
          />
          {mapProblem && (
            <p role="alert" className="mt-2 text-small text-bad">
              The map could not draw ({mapProblem}). The search still works.
            </p>
          )}
          {loaded.failed.length > 0 && (
            <p role="alert" className="mt-2 text-small text-bad">
              The outline file for {loaded.failed.map(provinceName).join(', ')} did not load, so those
              wards are listed but not drawn.{' '}
              <button
                type="button"
                onClick={retry}
                className="inline-flex min-h-[44px] items-center px-2 underline"
              >
                Try again
              </button>
            </p>
          )}
          {loaded.failed.length === 0 && notDrawn > 0 && (
            <p role="alert" className="mt-2 text-small text-bad">
              {notDrawn} listed wards have no outline and are not drawn.
            </p>
          )}

          <section aria-label="Colour key" className="mt-4">
            <h2 className="text-small font-semibold">
              {mode === 'residual'
                ? "Held-out (out-of-fold) model estimate compared with Stats SA's ward-level estimate"
                : "Model estimate compared with Stats SA's ward-level estimate"}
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
            {hasResiduals && (
              <p className="mt-2 text-caption text-muted">
                Every published model estimate is a held-out (out-of-fold) prediction, made by a model
                that was not trained on that ward. The two colour modes therefore match.
              </p>
            )}
            <p className="mt-2 text-caption text-muted">
              A difference shows two methods disagree. It does not show which figure is closer. The
              interval covers model error only.
            </p>
            {/* Provisional credit: see MDB_CREDIT_PROVISIONAL in lib/privateMap.ts. */}
            <p data-map-credit className="mt-2 text-caption text-muted">
              {MDB_CREDIT_PROVISIONAL}. Outlines are simplified and are not a boundary product.
            </p>
          </section>
        </div>
        <div className="mt-6 lg:col-start-2 lg:row-start-1 lg:mt-0">
          <fieldset>
            <legend className="mb-2 text-small font-semibold">Colour the wards by</legend>
            <div className="flex flex-col gap-1">
              <label className="inline-flex min-h-[44px] items-center gap-2 text-small">
                <input
                  type="radio"
                  name="colour-mode"
                  checked={mode === 'difference'}
                  onChange={() => setMode('difference')}
                />
                Model estimate compared with the Stats SA figure
              </label>
              {hasResiduals && (
                <label className="inline-flex min-h-[44px] items-center gap-2 text-small">
                  <input
                    type="radio"
                    name="colour-mode"
                    checked={mode === 'residual'}
                    onChange={() => setMode('residual')}
                  />
                  Held-out log error of the national model (private)
                </label>
              )}
            </div>
          </fieldset>

          <div className="mt-4 space-y-3">
            <label className="block text-small">
              <span className="font-semibold">Province</span>
              <select
                value={province}
                onChange={(event) => chooseProvince(event.target.value)}
                className="mt-1 block min-h-[44px] w-full rounded border border-ink bg-paper px-3"
              >
                <option value="">All provinces</option>
                {PROVINCES.map((p) => (
                  <option key={p.code} value={p.code}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-small">
              <span className="font-semibold">Search by municipality, ward number or ward code</span>
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                className="mt-1 block min-h-[44px] w-full rounded border border-ink bg-paper px-3"
              />
            </label>
          </div>

          <p role="status" className="mt-2 text-caption text-muted">
            {query.trim() === '' && province === ''
              ? 'Type a municipality name, or choose a province, to list wards.'
              : result.total === 0
                ? 'No ward matches that search.'
                : `${result.total.toLocaleString('en-ZA')} ${result.total === 1 ? 'ward matches' : 'wards match'}.` +
                  (result.total > MAX_LISTED ? ` Showing the first ${MAX_LISTED}, in ward code order.` : '')}
          </p>
          {result.listed.length > 0 && (
            <ul className="mt-2 max-h-[280px] divide-y divide-rule overflow-auto rounded border border-rule">
              {result.listed.map((ward) => (
                <li key={ward.id}>
                  <button
                    type="button"
                    onClick={() => selectWard(ward.id)}
                    aria-pressed={ward.id === selected}
                    className={`block min-h-[44px] w-full px-3 py-2 text-left text-small underline-offset-2 hover:underline ${
                      ward.id === selected ? 'bg-subtle' : ''
                    }`}
                  >
                    Ward {ward.number}, {ward.municipalityName}
                    <span className="block text-caption text-muted">
                      {provinceName(ward.province)}, ward code {ward.id}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}

          <div ref={panel} aria-live="polite" className="mt-6">
            {shown ? (
              <>
                <WardCard ward={shown} />
                {mode === 'residual' && (
                  <p className="mt-2 text-small">
                    Held-out log error of the national model for this ward:{' '}
                    {residualText(loaded.residuals.get(shown.id))}. It describes the same
                    comparison as the colour, and does not show which figure is closer.
                  </p>
                )}
              </>
            ) : (
              <p className="rounded border border-rule bg-subtle p-4 text-small">
                Select a ward on the map, or from the list, to see its figures.
              </p>
            )}
          </div>
        </div>

      </div>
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
