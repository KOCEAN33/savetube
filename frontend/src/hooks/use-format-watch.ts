import { useQuery } from "@tanstack/react-query"

import { api } from "@/lib/api"
import { queryKeys } from "@/lib/query-keys"
import { refetchMs } from "@/lib/refetch"

export function useFormatWatch(videoId: string, enabled = true) {
  return useQuery({
    enabled,
    queryKey: queryKeys.formatWatch(videoId),
    queryFn: () => api.formatWatch(videoId),
    refetchInterval: (query) => {
      const state = query.state.data?.replace?.state
      return refetchMs(state === "queued" || state === "running")
    },
  })
}
