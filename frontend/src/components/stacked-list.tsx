import { useId, useState, type ReactNode } from "react"

import { DetailsButton } from "@/components/details-button"

// What a list shows in place of its table while `useIsStacked` is true.
export function StackedList({
  label,
  empty,
  children,
}: {
  label: string
  // Shown when there is no row. Leave out where the page says so itself.
  empty?: string
  children: ReactNode[]
}) {
  if (children.length === 0)
    return empty ? (
      <p className="p-3 text-center text-sm text-muted-foreground">{empty}</p>
    ) : null
  return (
    <ul aria-label={label} className="flex flex-col divide-y text-sm">
      {children}
    </ul>
  )
}

// One row, read from the top: what it is, its state with the reason or the time,
// then what to do about it. A slot without content takes no space.
export function StackedRow({
  title,
  state,
  status,
  action,
  note,
  details,
  detailsLabel,
  open,
  onToggle,
}: {
  title: ReactNode
  state?: ReactNode
  // The reason or the time, beside the state. Wraps at most to a second line.
  status?: ReactNode
  action?: ReactNode
  // One quieter line, such as what happens next, the channel or the sizes.
  note?: ReactNode
  // Opens under the row through a button that `detailsLabel` names.
  details?: ReactNode
  detailsLabel?: string
  // Set both to hold the open state outside the row. Without them the row holds it.
  open?: boolean
  onToggle?: () => void
}) {
  const id = useId()
  const [ownOpen, setOwnOpen] = useState(false)
  const isOpen = open ?? ownOpen
  return (
    <li className="flex flex-col gap-1 p-3">
      <div className="line-clamp-2 font-medium wrap-anywhere">{title}</div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {state}
        {status && (
          <span className="line-clamp-2 min-w-0 flex-1 basis-20 text-muted-foreground wrap-anywhere">
            {status}
          </span>
        )}
        <div className="ml-auto flex shrink-0 items-center gap-1 empty:hidden">
          {action}
          {details && (
            <DetailsButton
              label={detailsLabel}
              open={isOpen}
              controls={id}
              onToggle={onToggle ?? (() => setOwnOpen(!ownOpen))}
            />
          )}
        </div>
      </div>
      {note && <div className="text-xs text-muted-foreground wrap-anywhere">{note}</div>}
      {details && isOpen && (
        <div id={id} className="pt-1">
          {details}
        </div>
      )}
    </li>
  )
}
