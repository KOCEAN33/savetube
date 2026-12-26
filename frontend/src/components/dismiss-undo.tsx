import { useState } from "react"
import { XIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { useLastDismissal, useRestore } from "@/hooks/use-dismiss"
import { formatCount } from "@/lib/format"

// Offers to undo the last dismissal, whichever list made it, until the user closes
// it or leaves the page. The layout keys it by the page.
export function DismissUndo() {
  const [since, setSince] = useState(() => Date.now())
  const items = useLastDismissal(since)
  const restore = useRestore()

  return (
    <div role="status" className="fixed inset-x-4 bottom-4 z-40 mx-auto w-fit empty:hidden">
      {items && (
        <div className="flex items-center gap-2 rounded-lg border bg-popover py-1.5 pr-1.5 pl-3 text-sm text-popover-foreground shadow-md">
          {restore.isError ? (
            <span className="text-destructive wrap-anywhere">
              Could not undo: {restore.error.message}
            </span>
          ) : (
            <span>
              {items.length === 1 ? "Failure" : `${formatCount(items.length)} failures`} dismissed
            </span>
          )}
          <Button
            size="sm"
            variant="outline"
            disabled={restore.isPending}
            onClick={() => restore.mutate(items, { onSuccess: () => setSince(Date.now()) })}
          >
            Undo
          </Button>
          <Button
            size="icon-sm"
            variant="ghost"
            aria-label="Close"
            onClick={() => {
              restore.reset()
              setSince(Date.now())
            }}
          >
            <XIcon />
          </Button>
        </div>
      )}
    </div>
  )
}
