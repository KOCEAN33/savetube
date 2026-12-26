import {
  useMutation,
  useMutationState,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query"

import { mutations } from "@/lib/api"
import { queryKeys } from "@/lib/query-keys"

type Dismissals = Parameters<typeof mutations.dismissAttention>[0]

const DISMISS_KEY = ["dismiss"]

// Every list of failures reads one dismissal state, so a change refetches each of
// them.
function refetchFailures(queryClient: QueryClient) {
  void queryClient.invalidateQueries({ queryKey: queryKeys.attention() })
  void queryClient.invalidateQueries({ queryKey: queryKeys.jobs() })
  void queryClient.invalidateQueries({ queryKey: queryKeys.encodes() })
}

export function useDismiss() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationKey: DISMISS_KEY,
    mutationFn: mutations.dismissAttention,
    onSettled: () => refetchFailures(queryClient),
  })
}

export function useRestore() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: mutations.restoreAttention,
    onSettled: () => refetchFailures(queryClient),
  })
}

// The newest dismissal any list made after `since`, once it is stored.
export function useLastDismissal(since: number): Dismissals | undefined {
  const last = useMutationState({
    filters: { mutationKey: DISMISS_KEY, status: "success" },
    select: ({ state }) => ({ at: state.submittedAt, items: state.variables as Dismissals }),
  }).at(-1)
  return last && last.at > since ? last.items : undefined
}
