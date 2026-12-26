import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { PauseIcon, PlayIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { useIsMobile } from "@/hooks/use-mobile"
import { api, mutations } from "@/lib/api"
import { IDLE_REFETCH_MS } from "@/lib/constants"
import { queryKeys } from "@/lib/query-keys"

// Pauses or resumes every archive download. Pausing does not ask first: a stopped
// download keeps its partial files, so Resume undoes it.
export function DownloadPauseToggle() {
  const queryClient = useQueryClient()
  const isMobile = useIsMobile()
  // The interval shows a change another tab made.
  const settings = useQuery({
    queryKey: queryKeys.downloadSettings(),
    queryFn: api.downloadSettings,
    refetchInterval: IDLE_REFETCH_MS,
  })
  const toggle = useMutation({
    mutationFn: mutations.setDownloadsPaused,
    onSuccess: (updated) => queryClient.setQueryData(queryKeys.downloadSettings(), updated),
  })

  if (!settings.data) return null
  const { paused } = settings.data
  return (
    <div className="flex items-center gap-2">
      {toggle.isError && (
        <span role="alert" title={toggle.error.message} className="text-xs text-destructive">
          {toggle.variables ? "Could not pause" : "Could not resume"}
        </span>
      )}
      {paused && !isMobile && (
        <Badge variant="destructive">
          <PauseIcon />
          Downloads paused
        </Badge>
      )}
      <Button
        size="sm"
        variant="outline"
        disabled={toggle.isPending}
        title={
          paused
            ? undefined
            : "Running downloads stop and continue after you resume. Live recordings keep running."
        }
        onClick={() => toggle.mutate(!paused)}
      >
        {paused ? <PlayIcon /> : <PauseIcon />}
        {paused ? "Resume" : isMobile ? "Pause" : "Pause downloads"}
      </Button>
    </div>
  )
}
