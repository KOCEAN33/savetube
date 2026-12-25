import { createContext, useContext, useEffect } from "react"

// Registers a form with unsaved changes at the leave guard, with the search parameters
// whose change unmounts it, and returns how to take it off. Null outside the guard: the
// add-channel dialog drops its fields when the user closes it.
export const UnsavedFormsContext = createContext<
  ((unmountedBy: readonly string[]) => () => void) | null
>(null)

// The search parameters that swap the part of the page around a form. A new value of any
// other one, such as a list's page, keeps the form.
export const UnmountedByContext = createContext<readonly string[]>([])

// While `unsaved` is true, the LeaveGuard above asks before the form goes.
export function useUnsavedChanges(unsaved: boolean) {
  const register = useContext(UnsavedFormsContext)
  const unmountedBy = useContext(UnmountedByContext)
  useEffect(() => {
    if (unsaved) return register?.(unmountedBy)
  }, [unsaved, register, unmountedBy])
}
