/** The pilot sentence (decision W4). The text comes from results.json, never from this code. */
export function PilotNotice({ text }: { text: string }) {
  return (
    <p
      data-pilot-notice
      className="rounded border border-rule bg-subtle px-4 py-3 text-small text-ink"
    >
      {text}
    </p>
  )
}
