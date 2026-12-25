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

// Asks before a form with unsaved changes goes, by a link, by back, or by closing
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
  // Each form's search parameters whose change unmounts it.
  const [forms, setForms] = useState<{ unmountedBy: readonly string[] }[]>([])
  const register = useCallback((unmountedBy: readonly string[]) => {
    const form = { unmountedBy }
    setForms((now) => [...now, form])
    return () => setForms((now) => now.filter((f) => f !== form))
  }, [])
  const unsaved = forms.length > 0
  const blocker = useBlocker(({ currentLocation, nextLocation }) => {
    if (currentLocation.pathname !== nextLocation.pathname) return unsaved
    const now = new URLSearchParams(currentLocation.search)
    const next = new URLSearchParams(nextLocation.search)
    return forms.some((f) => f.unmountedBy.some((name) => now.get(name) !== next.get(name)))
  })

  useEffect(() => {
    if (!unsaved) return
    const ask = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener("beforeunload", ask)
    return () => window.removeEventListener("beforeunload", ask)
  }, [unsaved])

  return (
    <UnsavedFormsContext value={register}>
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
