import { createContext, useContext, useEffect } from "react"

// Adds to the number of forms with unsaved changes that the leave guard holds.
export const UnsavedFormsContext = createContext<(change: number) => void>(() => {
  throw new Error("useUnsavedChanges needs a LeaveGuard above it")
})

// While `unsaved` is true, the LeaveGuard above asks before the page goes.
export function useUnsavedChanges(unsaved: boolean) {
  const changeCount = useContext(UnsavedFormsContext)
  useEffect(() => {
    if (!unsaved) return
    changeCount(1)
    return () => changeCount(-1)
  }, [unsaved, changeCount])
}
