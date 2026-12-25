import { useQueries, useQuery } from "@tanstack/react-query"
import { ArrowDownIcon, ArrowUpIcon, SearchIcon } from "lucide-react"
import { useParams, useSearchParams } from "react-router"

import { ChannelJobs } from "@/components/channel-jobs"
import { PlaylistFolds, StoredVideos } from "@/components/channel-videos"
import { Page } from "@/components/query-state"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { useSearchText } from "@/hooks/use-search-text"
import { api, type Channel, type Source, type VideoOrder, type VideoType } from "@/lib/api"
import { IDLE_REFETCH_MS } from "@/lib/constants"
import { formatCount } from "@/lib/format"
import { loadFailed } from "@/lib/load-state"
import { queryKeys } from "@/lib/query-keys"
import { ChannelHeader } from "@/pages/channel/channel-header"
import { SettingsTab } from "@/pages/channel/settings-tab"

const TABS = ["videos", "shorts", "live", "members", "playlists", "downloads", "settings"] as const
type ChannelTab = (typeof TABS)[number]
const TAB_LABEL: Record<ChannelTab, string> = {
  videos: "Videos",
  shorts: "Shorts",
  live: "Live",
  members: "Members",
  playlists: "Playlists",
  downloads: "Downloads",
  settings: "Settings",
}
const TAB_TYPE: Partial<Record<ChannelTab, VideoType>> = {
  videos: "videos",
  shorts: "shorts",
  live: "lives",
  members: "members",
}
const isTab = (v: string | null): v is ChannelTab => TABS.includes(v as ChannelTab)

// The page parameter of every list on a channel page: a tab's videos, each
// playlist fold, and the queued and finished jobs.
const PAGE_PARAM = /^(page|pl\d+|qpage|fpage)$/
const isPageParam = (name: string) => PAGE_PARAM.test(name)

// Complete videos per type by the channel list rule, for the tab counts.
function useTypeTotals(channelId: string): Partial<Record<VideoType, number>> {
  const types = Object.values(TAB_TYPE)
  const results = useQueries({
    queries: types.map((type) => ({
      queryKey: queryKeys.typeTotal({ listedBy: channelId, type, state: "complete", limit: 1 }),
      queryFn: () => api.videos({ listed_by: channelId, type, state: "complete", limit: 1 }),
    })),
  })
  return Object.fromEntries(types.map((t, i) => [t, results[i].data?.total]))
}

function ChannelView({ channel, sources }: { channel: Channel; sources: Source[] }) {
  const [params, setParams] = useSearchParams()
  const param = params.get("tab")
  const tab: ChannelTab = isTab(param) ? param : "videos"
  const order: VideoOrder = params.get("order") === "oldest" ? "oldest" : "newest"
  const { term, inputProps } = useSearchText("q", isPageParam)
  // The term follows the URL late, and a tab opens without the last one's search.
  const q = params.has("q") ? term : ""
  const totals = useTypeTotals(channel.id)
  const playlists = sources.filter((s) => s.kind === "playlist")
  const type = TAB_TYPE[tab]
  // Members shows only while the channel has a members-only video, or while the URL picks it.
  const tabs = TABS.filter((t) => t !== "members" || (totals.members ?? 0) > 0 || tab === t)
  const count = (t: ChannelTab) => {
    const ty = TAB_TYPE[t]
    if (ty) return totals[ty]
    if (t === "playlists") return playlists.length
    return undefined
  }

  // The sort is the one choice every list shares, so only it goes along to another tab.
  function selectTab(next: ChannelTab) {
    const updated = new URLSearchParams()
    if (next !== "videos") updated.set("tab", next)
    if (order === "oldest") updated.set("order", order)
    setParams(updated)
  }

  // Another order starts every list over at its first page.
  function toggleOrder() {
    const updated = new URLSearchParams(params)
    for (const key of [...updated.keys()]) if (isPageParam(key)) updated.delete(key)
    if (order === "newest") updated.set("order", "oldest")
    else updated.delete("order")
    setParams(updated)
  }

  return (
    <div className="flex flex-col gap-5 px-4 py-4 md:py-6 lg:px-6">
      <ChannelHeader channel={channel} sources={sources} />
      {/* Underlined tabs on a full-width rule, like YouTube's channel tabs. The
          ToggleGroup keeps its radiogroup role, which the smoke test targets. */}
      <div className="flex flex-wrap items-end gap-x-3 gap-y-2 border-b">
        <ToggleGroup
          type="single"
          size="lg"
          spacing={1}
          aria-label="Channel section"
          value={tab}
          onValueChange={(v) => isTab(v) && selectTab(v)}
          className="flex-wrap"
        >
          {tabs.map((t) => (
            <ToggleGroupItem
              key={t}
              value={t}
              className="-mb-px h-11 gap-1.5 rounded-none border-b-2 border-transparent px-4 text-base text-muted-foreground hover:bg-transparent hover:text-foreground data-[state=on]:border-foreground data-[state=on]:bg-transparent data-[state=on]:text-foreground"
            >
              {TAB_LABEL[t]}
              {count(t) !== undefined && (
                <span className="text-sm tabular-nums opacity-60">{formatCount(count(t) ?? 0)}</span>
              )}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        {(type || tab === "playlists") && (
          <div className="ml-auto flex flex-wrap items-center gap-2 pb-2">
            <div className="relative">
              <SearchIcon className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
              <Input
                type="search"
                aria-label={`Search ${TAB_LABEL[tab]}`}
                placeholder={tab === "playlists" ? "Filter playlists" : `Search ${TAB_LABEL[tab]}`}
                className="w-56 pl-8"
                {...inputProps}
              />
            </div>
            <Button variant="outline" size="sm" onClick={toggleOrder}>
              {order === "newest" ? <ArrowDownIcon /> : <ArrowUpIcon />}
              {order === "newest" ? "Newest first" : "Oldest first"}
            </Button>
          </div>
        )}
      </div>
      {tab === "downloads" ? (
        <div className="overflow-clip rounded-lg border empty:hidden">
          <ChannelJobs channelId={channel.id} />
        </div>
      ) : tab === "settings" ? (
        <SettingsTab channel={channel} sources={sources} />
      ) : (
        <div className="overflow-clip rounded-lg border empty:hidden">
          {type ? (
            <StoredVideos
              scope={{ listedBy: channel.id, type }}
              q={q}
              order={order}
              tiles={type === "shorts"}
            />
          ) : (
            <PlaylistFolds playlists={playlists} q={q} order={order} />
          )}
        </div>
      )}
    </div>
  )
}

export function ChannelPage() {
  const { id = "" } = useParams()
  const channels = useQuery({ queryKey: queryKeys.channels(), queryFn: api.channels })
  const sources = useQuery({
    queryKey: queryKeys.sources(),
    queryFn: api.sources,
    refetchInterval: IDLE_REFETCH_MS,
  })
  const channel = channels.data?.find((c) => c.id === id)
  const own = sources.data?.filter((s) => s.channel_id === id) ?? []

  if (!channels.data || !sources.data) {
    if (loadFailed(channels) || loadFailed(sources)) return null
    return (
      <Page>
        <Skeleton className="h-64 w-full" />
      </Page>
    )
  }
  if (!channel)
    return (
      <Page>
        <p className="text-sm text-muted-foreground">No channel {id}.</p>
      </Page>
    )

  // Keyed so no field of one channel's settings shows on another.
  return <ChannelView key={channel.id} channel={channel} sources={own} />
}
