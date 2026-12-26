import { useMutation, useQueryClient } from "@tanstack/react-query"
import { ExternalLinkIcon, PauseIcon, PlayIcon } from "lucide-react"

import { ChannelAvatar } from "@/components/channel-avatar"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { mutations, type Channel, type Source } from "@/lib/api"
import { channelBase } from "@/lib/channel"
import { formatBytes, formatClock, formatCount } from "@/lib/format"
import { queryKeys } from "@/lib/query-keys"
import { storeChannel } from "@/pages/channel/stored"

// Like the header's pause of every download, it does not ask first: Resume undoes it.
function ChannelPauseToggle({ channel }: { channel: Channel }) {
  const queryClient = useQueryClient()
  const toggle = useMutation({
    mutationFn: (paused: boolean) => mutations.updateChannel(channel.id, { paused }),
    onSuccess: (saved) => {
      storeChannel(queryClient, saved)
      void queryClient.invalidateQueries({ queryKey: queryKeys.jobs() })
    },
  })
  const { paused } = channel
  return (
    <div className="flex shrink-0 items-center gap-2">
      {toggle.isError && (
        <span role="alert" title={toggle.error.message} className="text-xs text-destructive">
          {toggle.variables ? "Could not pause" : "Could not resume"}
        </span>
      )}
      <Button
        size="sm"
        variant="outline"
        disabled={toggle.isPending}
        title={
          paused
            ? undefined
            : "Its running downloads stop and its queued ones wait until you resume. Live recordings keep running."
        }
        onClick={() => toggle.mutate(!paused)}
      >
        {paused ? <PlayIcon /> : <PauseIcon />}
        {paused ? "Resume channel" : "Pause channel"}
      </Button>
    </div>
  )
}

export function ChannelHeader({ channel, sources }: { channel: Channel; sources: Source[] }) {
  const top = sources.filter((s) => s.parent_id === null)
  const notQueueing = top.length > 0 && top.every((s) => !s.archiving)
  const failing = sources.filter((s) => s.enabled && s.last_error).length
  const lastPoll = sources
    .map((s) => s.last_polled_at)
    .filter((t) => t !== null)
    .sort()
    .at(-1)
  const stats = [
    ["Stored", formatCount(channel.video_count)],
    ["Size", formatBytes(channel.bytes)],
    ["Sources", formatCount(sources.length)],
    ["Last poll", lastPoll ? formatClock(lastPoll) : "waiting"],
  ]
  return (
    // The button keeps its place when pausing adds a badge.
    <div className="flex flex-col items-start gap-3 @2xl/main:flex-row @2xl/main:justify-between">
      <div className="flex max-w-full min-w-0 flex-wrap items-center gap-x-6 gap-y-3">
        <div className="flex max-w-full min-w-0 items-center gap-3">
          <ChannelAvatar name={channel.name} url={channel.avatar_url} className="size-12" />
          <div className="flex min-w-0 flex-col">
            <h2 className="truncate text-lg font-semibold" title={channel.name}>
              {channel.name}
            </h2>
            <a
              className="flex w-fit max-w-full items-center gap-1 text-xs text-muted-foreground hover:underline"
              href={channelBase(channel.id, sources)}
              target="_blank"
              rel="noreferrer"
            >
              <span className="truncate">{channel.handle ?? channel.id}</span>
              <ExternalLinkIcon className="size-3 shrink-0" />
            </a>
          </div>
        </div>
        <dl className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
          {stats.map(([label, value]) => (
            <div key={label} className="flex items-baseline gap-1.5">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
        <div className="flex flex-wrap gap-1">
          {channel.watch_lives && <Badge>recording lives</Badge>}
          {channel.paused && (
            <Badge variant="destructive">
              <PauseIcon />
              Channel paused
            </Badge>
          )}
          {notQueueing && <Badge variant="secondary">not queueing</Badge>}
          {failing > 0 && <Badge variant="destructive">{failing} failing</Badge>}
        </div>
      </div>
      <ChannelPauseToggle channel={channel} />
    </div>
  )
}
