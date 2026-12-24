'use client'

// The ward map (decisions L10, W12, W20, P25). It reads files from the same origin and nothing
// else: the site's own ward index and one simplified outline file per province. There is no
// basemap, no tile server and no font or sprite fetch: the style below has one background layer
// and the ward outlines are the only drawing.
import 'maplibre-gl/dist/maplibre-gl.css'
import type { GeoJSONSource, Map as MapLibreMap, MapLayerMouseEvent } from 'maplibre-gl'
import Link from 'next/link'
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  MDB_CREDIT,
  MDB_PORTAL,
  MapDataError,
  NO_DATA_COLOUR,
  boundsOf,
  colouredCollection,
  densityText,
  differenceScale,
  parseIndex,
  parseOutlines,
  populationScale,
  undrawn,
  unionBounds,
  type Bounds,
  type OutlineCollection,
  type OutlineFeature,
  type OutlineIndex,
  type Scale,
} from '@/lib/wardMap'
import { PROVINCES, provinceName } from '@/lib/provinces'
import { MAX_LISTED, isWardIndex, searchWards, toWards, type Ward } from '@/lib/wards'
import { WardCard } from './WardCard'

const OUTLINES = '/outlines'
// Copied beside the pages by scripts/map-data-lib.mjs: MapLibre's drawing worker, same origin.
const WORKER_URL = '/map-worker/maplibre-gl-worker.mjs'
const ZOOM_BUTTON_CSS = '.maplibregl-ctrl-group button{width:44px;height:44px}'
const MAP_LABEL =
  "Map of South Africa's wards, coloured by the model's 2022 estimate of people per km² or by how it compares with Stats SA's ward-level estimate. The ward search reaches every ward and its figures."

/** One more colour view, passed in by the private build (decision P25). */
export interface ExtraView {
  label: string
  heading: string
  note: string
  scale: Scale
  wardNote: (wardId: string) => string
}

type View = 'population' | 'difference' | 'extra'

interface Loaded {
  wards: Ward[]
  byId: Map<string, Ward>
  index: OutlineIndex
  /** The province files that loaded, in the index's order. */
  collections: OutlineCollection[]
  featureById: Map<string, OutlineFeature>
  /** Provinces whose file did not load. Their wards are listed but not drawn. */
  failed: string[]
}

type Load = { state: 'loading' } | { state: 'failed'; message: string } | { state: 'ready'; data: Loaded }

async function fetchJson(url: string): Promise<unknown> {
  const response = await fetch(url)
  if (!response.ok) throw new MapDataError(`${url} answered ${response.status}`)
  return response.json()
}

async function loadAll(): Promise<Loaded> {
  const [wardJson, indexJson] = await Promise.all([
    fetchJson('/data/wards.json'),
    fetchJson(`${OUTLINES}/index.json`),
  ])
  if (!isWardIndex(wardJson)) throw new MapDataError('the ward index is not in the expected shape')
  const wards = toWards(wardJson)
  const index = parseIndex(indexJson)
  // One static file per province, all fetched at once.
  const settled = await Promise.allSettled(
    index.provinces.map((entry) =>
      fetchJson(`${OUTLINES}/${entry.file}`).then(parseOutlines),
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
  return {
    wards,
    byId: new Map(wards.map((ward) => [ward.id, ward])),
    index,
    collections,
    featureById: new Map(
      collections.flatMap((c) => c.features.map((f): [string, OutlineFeature] => [f.properties.ward_id, f])),
    ),
    failed,
  }
}

export function WardMap({ extraView }: { extraView?: ExtraView }) {
  const [load, setLoad] = useState<Load>({ state: 'loading' })
  const [attempt, setAttempt] = useState(0)
  const [view, setView] = useState<View>('population')
  const [hovered, setHovered] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [mapProblem, setMapProblem] = useState<string | null>(null)
  /** False until the wards are on the screen, which can be seconds after the data arrives. */
  const [drawn, setDrawn] = useState(false)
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
    setMapProblem(null)
    setDrawn(false)
    setLoad({ state: 'loading' })
    setAttempt((n) => n + 1)
  }

  const data = load.state === 'ready' ? load.data : null
  const scale = useMemo(() => {
    if (!data) return null
    if (view === 'extra' && extraView) return extraView.scale
    return view === 'difference' ? differenceScale(data.byId) : populationScale(data.byId)
  }, [data, view, extraView])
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
          // Closer than this, a 250 m simplification reads as a real street-level border.
          maxZoom: 12,
          attributionControl: false,
          // One finger scrolls the page and two move the map, so the map never traps a phone reader.
          cooperativeGestures: true,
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
              // Thin when zoomed out, so the borders do not cover the colour of small urban wards.
              'line-width': ['interpolate', ['linear'], ['zoom'], 5, 0.12, 7, 0.4, 10, 1],
            },
          })
          map.addLayer({
            id: 'ward-selected',
            type: 'line',
            source: 'wards',
            filter: ['==', ['get', 'ward_id'], selectedRef.current ?? ''],
            paint: { 'line-color': '#1b1b19', 'line-width': 3 },
          })
          map.once('idle', () => {
            if (!cancelled) setDrawn(true)
          })
        })
        map.on('mouseenter', 'wards-fill', () => {
          if (map) map.getCanvas().style.cursor = 'pointer'
        })
        map.on('mousemove', 'wards-fill', (event: MapLayerMouseEvent) => {
          const code = event.features?.[0]?.properties?.ward_id
          setHovered(typeof code === 'string' ? code : null)
        })
        map.on('mouseleave', 'wards-fill', () => {
          if (map) map.getCanvas().style.cursor = ''
          setHovered(null)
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
    if (feature) fit(boundsOf(feature), 60, 11)
  }

  const result = useMemo(
    () => (data ? searchWards(data.wards, query, province) : { listed: [], total: 0 }),
    [data, query, province],
  )

  if (load.state === 'loading') {
    return <p role="status">Loading the ward outlines and estimates.</p>
  }
  if (load.state === 'failed') {
    return (
      <div role="alert" className="rounded border-2 border-bad px-4 py-3">
        <p className="font-semibold text-bad">The map did not load.</p>
        <p className="text-small">
          {load.message}. Check your connection and try again. Every ward’s estimate and interval is also on the{' '}
          <Link href="/wards/" className="link">
            ward lookup page
          </Link>
          .
        </p>
        <button
          type="button"
          onClick={retry}
          className="mt-2 min-h-[44px] rounded border border-ink px-4 font-semibold hover:bg-subtle"
        >
          Try again
        </button>
      </div>
    )
  }

  const { data: loaded } = load
  const shown = selected ? loaded.byId.get(selected) : undefined
  const shownArea = selected ? loaded.featureById.get(selected)?.properties.area_km2 : undefined
  const pointed = hovered ? loaded.byId.get(hovered) : undefined
  const notDrawn = undrawn(loaded.wards, loaded.collections)

  return (
    <div className="xl:-mx-32">
      <fieldset>
        <legend className="mb-2 text-small font-semibold">Colour the wards by</legend>
        <div className="flex flex-col sm:flex-row sm:flex-wrap sm:gap-x-6">
          {(
            [
              ['population', 'Estimated population (people per km²)'],
              ['difference', 'Difference from the Stats SA figure'],
              ...(extraView ? [['extra', extraView.label] as const] : []),
            ] as const
          ).map(([value, label]) => (
            <label key={value} className="inline-flex min-h-[44px] items-center gap-2 text-small">
              <input
                type="radio"
                name="map-view"
                className="h-5 w-5"
                checked={view === value}
                onChange={() => setView(value)}
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="mt-2 lg:grid lg:grid-cols-[minmax(0,1fr)_380px] lg:gap-8">
        <div className="lg:col-start-1 lg:row-start-1">
          <style>{ZOOM_BUTTON_CSS}</style>
          <div className="relative">
            <div
              ref={container}
              className="h-[420px] w-full rounded border border-rule sm:h-[540px] lg:h-[520px]"
            />
            {!drawn && !mapProblem && (
              <p
                role="status"
                className="pointer-events-none absolute inset-0 flex items-center justify-center px-4 text-center text-small"
              >
                <span className="rounded bg-paper px-3 py-2">Drawing the map. This can take a few seconds.</span>
              </p>
            )}
            {/* A mouse-only hint. The search list names every ward for everyone else. */}
            {pointed && (
              <p
                aria-hidden="true"
                className="pointer-events-none absolute left-2 top-2 max-w-[70%] rounded bg-paper px-2 py-1 text-caption"
              >
                Ward {pointed.number}, {pointed.municipalityName}
              </p>
            )}
          </div>
          <p data-map-credit className="mt-2 text-caption text-muted">
            {MDB_CREDIT}{' '}
            <a className="link" href={MDB_PORTAL}>
              MDB open data portal
            </a>
            . The Municipal Demarcation Board (MDB) is the producer and custodian of the boundary
            data. These outlines are not an MDB product, and MDB has not endorsed this project.
          </p>
          {mapProblem && (
            <p role="alert" className="mt-2 text-small text-bad">
              The map reported a problem ({mapProblem}) and may not be drawn in full. The search still works.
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
              {view === 'extra' && extraView
                ? extraView.heading
                : view === 'difference'
                  ? "Model estimate compared with Stats SA's ward-level estimate"
                  : 'Model estimate of 2022 population, as people per km²'}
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
              {view !== 'population' && (
                <li className="flex items-center gap-2 text-caption">
                  <span
                    aria-hidden="true"
                    className="inline-block h-4 w-6 border border-ink"
                    style={{ backgroundColor: NO_DATA_COLOUR }}
                  />
                  No figure to compare
                </li>
              )}
            </ul>
            <p className="mt-2 text-caption text-muted">
              {view === 'population'
                ? 'The colour is the estimate divided by the ward’s area. Wards cover very different areas, so a map coloured by the number of people would be filled by the largest, emptiest wards. The colour does not show the interval. Choose a ward to see it.'
                : 'A difference shows two methods disagree. It does not show which figure is closer. The interval covers model error only. Large wards with few people fill much of the map, so the area of a colour does not show how many people or wards it covers.'}
            </p>
            {view === 'extra' && extraView && (
              <p className="mt-2 text-caption text-muted">{extraView.note}</p>
            )}
            <p className="mt-2 text-caption text-muted">
              Nothing here is ranked, and the key shows no counts. Outlines are simplified, so small
              gaps can show between wards. Do not use them to decide which ward a place is in.
            </p>
          </section>
        </div>
        <div className="mt-6 lg:col-start-2 lg:row-start-1 lg:mt-0">
          <div className="space-y-3">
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
                {view === 'population' && shownArea !== undefined && (
                  <p className="mt-2 text-small">{densityText(shown, shownArea)}</p>
                )}
                {view === 'extra' && extraView && (
                  <p className="mt-2 text-small">{extraView.wardNote(shown.id)}</p>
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
