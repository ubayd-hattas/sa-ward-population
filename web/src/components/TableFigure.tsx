import type { ReactNode } from 'react'
import { PilotNotice } from './PilotNotice'

interface Props {
  caption: string
  pilotNotice: string
  /** Shown instead of the table when there are no rows. */
  empty: boolean
  children: ReactNode
}

/** A captioned, scrollable table with the pilot sentence beside it (responsible-ai.md). */
export function TableFigure({ caption, pilotNotice, empty, children }: Props) {
  if (empty) {
    return (
      <p role="status" className="rounded border border-rule bg-subtle px-4 py-3 text-small">
        This release has no rows for: {caption}
      </p>
    )
  }
  return (
    <div className="my-6">
      {/* tabIndex lets keyboard users scroll a wide table. */}
      <div
        tabIndex={0}
        role="region"
        aria-label={`${caption} (scrollable)`}
        className="overflow-x-auto rounded border border-rule"
      >
        <table className="w-full min-w-[40rem] border-collapse text-left text-small">
          <caption className="bg-subtle px-3 py-2 text-left font-semibold">{caption}</caption>
          {children}
        </table>
      </div>
      <div className="mt-2">
        <PilotNotice text={pilotNotice} />
      </div>
    </div>
  )
}

export const th = 'border-t border-rule px-3 py-2 align-bottom font-semibold'
export const td = 'border-t border-rule px-3 py-2 align-top tabular-nums'
