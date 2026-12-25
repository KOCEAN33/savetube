import { useState } from "react"

// The ids of a list's opened rows, and the toggle of one. Held above the layouts of the
// list, so a row stays open when the width swaps them.
export function useOpenRows(): [Set<number>, (id: number) => void] {
  const [open, setOpen] = useState<Set<number>>(new Set())
  function toggle(id: number) {
    const next = new Set(open)
    if (!next.delete(id)) next.add(id)
    setOpen(next)
  }
  return [open, toggle]
}
