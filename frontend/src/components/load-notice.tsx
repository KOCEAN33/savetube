import { useCallback, useSyncExternalStore } from "react"
import { notifyManager, useQueryClient, type Query, type QueryCache } from "@tanstack/react-query"

import { isPermanent, loadFailed, loadLabel } from "@/lib/load-state"
import { queryKeys } from "@/lib/query-keys"

interface Failures {
  // Nothing on the page loads.
  unreachable: boolean
  missing: string[]
  // Failed refetches whose last answer is still on the page.
  stale: string[]
  // What no retry changes, such as an unknown video, with the API's reason.
  refused: string[]
}

// A poll clears the error of a query without data until its answer, so the last
// refusal stays here meanwhile.
const refusals = new WeakMap<Query, string>()

function failures(cache: QueryCache): Failures {
  const missing = new Set<string>()
  const stale = new Set<string>()
  const refused = new Set<string>()
  let answered = false
  for (const query of cache.findAll({ type: "active" })) {
    const label = loadLabel(query.queryKey)
    if (label === null) continue
    const { data, error, status } = query.state
    if (error && isPermanent(error)) refusals.set(query, error.message)
    else if (error || data !== undefined) refusals.delete(query)
    const refusal = refusals.get(query)
    if (refusal !== undefined) refused.add(`Could not load ${label}: ${refusal}`)
    else if (loadFailed(query.state)) missing.add(label)
    else if (status === "error") stale.add(label)
    // The layout renders only after /api/me answered, so that answer says nothing.
    else if (data !== undefined && query.queryKey[0] !== queryKeys.me()[0]) answered = true
  }
  return {
    unreachable: missing.size + stale.size > 0 && refused.size === 0 && !answered,
    missing: [...missing],
    stale: [...stale],
    refused: [...refused],
  }
}

// Every failed load of the page, the header and the sidebar in one place. The
// parts that miss their data render nothing, and each query retries on its own.
export function LoadNotice() {
  const cache = useQueryClient().getQueryCache()
  // A string, because the store compares snapshots by identity.
  const snapshot = useSyncExternalStore(
    useCallback((onChange) => cache.subscribe(notifyManager.batchCalls(onChange)), [cache]),
    () => JSON.stringify(failures(cache)),
  )
  const { unreachable, missing, stale, refused } = JSON.parse(snapshot) as Failures
  const retrying = missing.length + stale.length > 0
  let heading = missing.length > 0 ? "Some data did not load" : "Some data is out of date"
  if (unreachable) heading = "Could not reach the server"

  return (
    <div data-slot="load-notice" role="status" className="flex flex-col gap-1 px-4 pt-4 text-sm empty:hidden lg:px-6">
      {refused.map((message) => (
        <p key={message} className="font-medium break-words">
          {message}
        </p>
      ))}
      {retrying && (
        <>
          <p className="font-medium">{heading}</p>
          <p className="text-muted-foreground">
            {missing.length > 0 && `Could not load: ${missing.join(", ")}. `}
            {stale.length > 0 && `Could not refresh: ${stale.join(", ")}. `}
            Trying again automatically.
            {unreachable && " Downloads may still be running."}
          </p>
        </>
      )}
    </div>
  )
}
