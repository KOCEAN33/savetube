import type { QueryClient } from "@tanstack/react-query"

import type { Channel, Source } from "@/lib/api"
import { queryKeys } from "@/lib/query-keys"

// Put what the API answered to a load or a save in the lists every page reads.
export function storeChannel(queryClient: QueryClient, saved: Channel) {
  queryClient.setQueryData<Channel[]>(queryKeys.channels(), (all) =>
    all?.map((c) => (c.id === saved.id ? saved : c)),
  )
}

export function storeSources(queryClient: QueryClient, saved: Source[]) {
  queryClient.setQueryData<Source[]>(queryKeys.sources(), (all) =>
    all?.map((s) => saved.find((n) => n.id === s.id) ?? s),
  )
}
