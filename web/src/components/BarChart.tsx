// A horizontal bar chart drawn as plain SVG at build time. No chart library: two charts with
// seven bars each do not need one, and this adds nothing to the page's JavaScript.

export interface Bar {
  label: string
  /** A fraction from 0 to the axis maximum. */
  value: number
  /** The bar that is the model estimate, drawn in the accent colour. */
  emphasis?: boolean
}

interface Band {
  from: number
  to: number
  label: string
}

interface Props {
  id: string
  title: string
  /** Full text alternative: what the chart shows, in words. */
  description: string
  bars: Bar[]
  axisMax: number
  band?: Band
  /** What the axis measures, shown under it. */
  axisLabel: string
}

const WIDTH = 360
const LABEL_W = 96
const PLOT_X = 102
const PLOT_W = 200
const BAR_H = 18
const ROW_H = 28
const TOP = 30

function percentText(fraction: number): string {
  return `${(fraction * 100).toFixed(1)}%`
}

export function BarChart({ id, title, description, bars, axisMax, band, axisLabel }: Props) {
  const x = (value: number) => PLOT_X + (Math.min(value, axisMax) / axisMax) * PLOT_W
  const plotBottom = TOP + bars.length * ROW_H
  const height = plotBottom + 44
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => t * axisMax)

  return (
    <svg
      role="img"
      aria-labelledby={`${id}-title ${id}-desc`}
      viewBox={`0 0 ${WIDTH} ${height}`}
      className="h-auto w-full max-w-xl"
    >
      <title id={`${id}-title`}>{title}</title>
      <desc id={`${id}-desc`}>{description}</desc>

      {band && (
        <g>
          <rect
            x={x(band.from)}
            y={TOP - 6}
            width={x(band.to) - x(band.from)}
            height={plotBottom - TOP + 6}
            className="fill-gold-400"
            fillOpacity={0.45}
          />
          <text x={x(band.to)} y={TOP - 12} textAnchor="end" className="fill-ink" fontSize={13}>
            {band.label}
          </text>
        </g>
      )}

      {ticks.map((tick) => (
        <g key={tick}>
          <line
            x1={x(tick)}
            x2={x(tick)}
            y1={TOP - 6}
            y2={plotBottom}
            className="stroke-rule"
            strokeWidth={1}
          />
          <text
            x={x(tick)}
            y={plotBottom + 15}
            textAnchor="middle"
            className="fill-muted"
            fontSize={13}
          >
            {Math.round(tick * 100)}%
          </text>
        </g>
      ))}

      {bars.map((bar, i) => {
        const y = TOP + i * ROW_H
        const width = x(bar.value) - PLOT_X
        return (
          <g key={bar.label}>
            <text
              x={LABEL_W}
              y={y + BAR_H / 2 + 4}
              textAnchor="end"
              className="fill-ink"
              fontSize={13}
            >
              {bar.label}
            </text>
            <rect
              x={PLOT_X}
              y={y}
              width={Math.max(width, 1)}
              height={BAR_H}
              className={bar.emphasis ? 'fill-accent' : 'fill-muted'}
            />
            <text x={PLOT_X + width + 4} y={y + BAR_H / 2 + 4} className="fill-ink" fontSize={13}>
              {percentText(bar.value)}
            </text>
          </g>
        )
      })}

      <text
        x={PLOT_X + PLOT_W / 2}
        y={plotBottom + 36}
        textAnchor="middle"
        className="fill-muted"
        fontSize={13}
      >
        {axisLabel}
      </text>
    </svg>
  )
}
