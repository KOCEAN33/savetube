import { useEffect, useRef, type ChangeEvent } from "react"
import { useLocation, useNavigationType, useSearchParams } from "react-router"

import { useDebounced } from "@/hooks/use-debounced"

// A search box whose text lives in the URL under `key`, so back and reload restore it.
// `term` is what to query for: it follows the text once the typing pauses. `inputProps`
// go on the Input. A new text drops the page parameters that `isPageKey` names.
export function useSearchText(
  key = "q",
  isPageKey: (name: string) => boolean = (name) => name === "page",
) {
  const [params, setParams] = useSearchParams()
  const { key: visit } = useLocation()
  const action = useNavigationType()
  const ref = useRef<HTMLInputElement>(null)
  const text = params.get(key) ?? ""
  const term = useDebounced(text.trim(), 300)

  // The input keeps its own text, because the router renders a new URL late, which
  // would undo letters typed meanwhile and break an IME. Typing replaces the history
  // entry, so any other navigation means the URL's text is the newer one.
  useEffect(() => {
    if (action !== "REPLACE" && ref.current) ref.current.value = text
  }, [visit, action, text])

  function onChange(e: ChangeEvent<HTMLInputElement>) {
    const next = new URLSearchParams(params)
    for (const name of [...next.keys()]) if (isPageKey(name)) next.delete(name)
    if (e.target.value.trim()) next.set(key, e.target.value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  return { term, inputProps: { ref, defaultValue: text, onChange } }
}
