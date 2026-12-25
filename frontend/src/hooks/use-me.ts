import { useQuery } from "@tanstack/react-query"

import { api, ApiError, type Me } from "@/lib/api"
import { IDLE_REFETCH_MS } from "@/lib/constants"
import { retryFailedMs } from "@/lib/load-state"
import { queryKeys } from "@/lib/query-keys"

// Null means signed out. As an answer and not an error, it stays through a
// refetch, so the login wall does not give way to the app meanwhile.
async function me(): Promise<Me | null> {
  try {
    return await api.me()
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null
    throw error
  }
}

export function useMe() {
  return useQuery({
    queryKey: queryKeys.me(),
    queryFn: me,
    // Coming back from a login in another tab lifts the wall at once. The interval
    // lifts it in a window that stayed in view beside that login.
    refetchOnWindowFocus: "always",
    refetchInterval: (query) =>
      query.state.data === null ? IDLE_REFETCH_MS : retryFailedMs(query),
  })
}
