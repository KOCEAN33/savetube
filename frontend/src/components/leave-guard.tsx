import { useCallback, useEffect, useState, type ReactNode } from "react"
import { useBlocker } from "react-router"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { UnsavedFormsContext } from "@/hooks/use-unsaved-changes"

// Asks before a page with unsaved changes goes, by a link, by back, or by closing
// or reloading the tab. One guard serves every form, because the router holds
// only one blocker: https://reactrouter.com/api/hooks/useBlocker
export function LeaveGuard({
  signedOut,
  children,
}: {
  // The login wall covers the page: a navigation waits, and the question comes after it.
  signedOut: boolean
  children: ReactNode
}) {
  const [forms, setForms] = useState(0)
  const changeCount = useCallback((change: number) => setForms((n) => n + change), [])
  const unsaved = forms > 0
  // A new search on the same path, such as a list's next page, keeps the page and its forms.
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      unsaved && currentLocation.pathname !== nextLocation.pathname,
  )

  useEffect(() => {
    if (!unsaved) return
    const ask = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener("beforeunload", ask)
    return () => window.removeEventListener("beforeunload", ask)
  }, [unsaved])

  return (
    <UnsavedFormsContext value={changeCount}>
      {children}
      <Dialog
        open={blocker.state === "blocked" && !signedOut}
        onOpenChange={() => blocker.reset?.()}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Leave without saving?</DialogTitle>
            <DialogDescription>Your unsaved changes on this page will be lost.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => blocker.reset?.()}>
              Keep editing
            </Button>
            <Button variant="destructive" onClick={() => blocker.proceed?.()}>
              Discard and leave
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </UnsavedFormsContext>
  )
}
