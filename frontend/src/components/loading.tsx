export function Loading({ label }: { label: string }) {
  return <div className="space-y-2 px-4 py-5" role="status" aria-label={label}>
    <span className="sr-only">{label}</span>
    <div aria-hidden className="h-3 w-2/3 max-w-80 rounded bg-muted" />
    <div aria-hidden className="h-3 w-1/3 max-w-44 rounded bg-muted" />
  </div>
}
