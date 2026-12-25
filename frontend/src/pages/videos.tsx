import { useState } from "react"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { ArrowDownIcon, ArrowUpIcon, ChevronDownIcon } from "lucide-react"
import { Link, useNavigate, useSearchParams } from "react-router"

import { Pagination } from "@/components/pagination"
import { Page, PageSection, QueryState } from "@/components/query-state"
import { StackedList, StackedRow } from "@/components/stacked-list"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useIsMobile } from "@/hooks/use-mobile"
import { usePageParam } from "@/hooks/use-page-param"
import { useSearchText } from "@/hooks/use-search-text"
import { api, type Video, type VideoOrder, type VideoState, type VideoType } from "@/lib/api"
import { DOWNLOAD_KINDS, IDLE_REFETCH_MS } from "@/lib/constants"
import { formatBytes, formatCount, formatDuration, formatUploadDate } from "@/lib/format"
import { retryFailedMs, shownData } from "@/lib/load-state"
import { channelHref } from "@/lib/nav"
import { fullQuality, videoQuality } from "@/lib/quality"
import { queryKeys } from "@/lib/query-keys"
import { refetchMs } from "@/lib/refetch"
import { cn } from "@/lib/utils"

const PAGE_SIZE = 50
const ALL = "all"
const TYPES: VideoType[] = ["videos", "shorts", "lives", "members"]
// GET /api/videos leaves deleted videos out, so the filter does too.
const STATES: VideoState[] = ["complete", "staged", "downloading", "pending", "failed", "gone"]
// The orders of each sortable column: the most first, then the least.
const UPLOADED: [VideoOrder, VideoOrder] = ["newest", "oldest"]
const DURATION: [VideoOrder, VideoOrder] = ["longest", "shortest"]
const SIZE: [VideoOrder, VideoOrder] = ["largest", "smallest"]
const ORDER_LABEL: Record<VideoOrder, string> = {
  newest: "Newest first",
  oldest: "Oldest first",
  longest: "Longest first",
  shortest: "Shortest first",
  largest: "Largest first",
  smallest: "Smallest first",
}
const ORDERS = Object.keys(ORDER_LABEL) as VideoOrder[]
const DEFAULT_ORDER: VideoOrder = "newest"


interface FilterGroup {
  // A parameter of the URL and of GET /api/videos.
  key: "vcodec" | "height" | "premium" | "acodec"
  label: string
  all: string
  options: [value: string, label: string][]
}

// The groups of the Quality menu.
const QUALITY: FilterGroup[] = [
  {
    key: "vcodec",
    label: "Video codec",
    all: "All codecs",
    options: [
      ["av1", "AV1"],
      ["vp9", "VP9"],
      ["h264", "H.264"],
      ["other", "Other codecs"],
    ],
  },
  {
    key: "height",
    label: "Resolution",
    all: "All resolutions",
    options: [
      ["2160", "2160p+"],
      ["1440", "1440p"],
      ["1080", "1080p"],
      ["720", "720p"],
      ["below", "Below 720p"],
    ],
  },
  {
    key: "premium",
    label: "Format",
    all: "Any format",
    options: [
      ["true", "Premium"],
      ["false", "Not Premium"],
    ],
  },
  {
    key: "acodec",
    label: "Audio codec",
    all: "All audio",
    options: [
      ["opus", "Opus"],
      ["aac", "AAC"],
    ],
  },
]

type QualityFilter = Record<FilterGroup["key"], string | undefined>

// The page's URL parameters. A value the API does not take reads as no filter.
function parseFilters(params: URLSearchParams) {
  const oneOf = <T extends string>(key: string, allowed: T[]) =>
    allowed.find((value) => value === params.get(key))
  return {
    type: oneOf("type", TYPES),
    state: oneOf("state", STATES),
    channelId: params.get("channel_id") ?? undefined,
    // One entry per name, because a group's member channels share it.
    channelName: params.get("channel_name") ?? undefined,
    // From a channel page: its uploads and the videos its sources list.
    listedBy: params.get("listed_by") ?? undefined,
    quality: Object.fromEntries(
      QUALITY.map((g) => [g.key, oneOf(g.key, g.options.map(([value]) => value))]),
    ) as QualityFilter,
    order: oneOf("order", ORDERS) ?? DEFAULT_ORDER,
  }
}

const videoHref = (id: string) => `/videos/${encodeURIComponent(id)}`

// The percentage of each running download, by video, while the list shows one.
function useProgress(videos: Video[] | undefined): Map<string, number> {
  const running = useQuery({
    queryKey: queryKeys.runningJobs(),
    queryFn: () => api.jobs({ kind: DOWNLOAD_KINDS, state: ["running"] }),
    enabled: videos?.some((v) => v.state === "downloading") ?? false,
    refetchInterval: (q) => refetchMs(Boolean(q.state.data?.length)),
  })
  const percent = new Map<string, number>()
  for (const { video_id, progress } of running.data ?? [])
    if (video_id && progress && "pct" in progress && progress.pct !== null)
      percent.set(video_id, Math.round(progress.pct))
  return percent
}

// Blank for a complete video, so only what needs a look stands out.
function StateBadge({ video, percent }: { video: Video; percent: number | undefined }) {
  if (video.state === "complete") return null
  const lost = video.state === "failed" || video.state === "gone"
  return (
    <Badge variant={lost ? "destructive" : "secondary"}>
      {video.state}
      {video.state === "downloading" && percent !== undefined && ` ${percent}%`}
    </Badge>
  )
}

function FilterSelect({
  label,
  all,
  value,
  options,
  onChange,
  className,
}: {
  label: string
  // The choice that filters nothing.
  all: string
  value: string | undefined
  options: string[]
  onChange: (value: string | undefined) => void
  className: string
}) {
  return (
    <Select value={value ?? ALL} onValueChange={(v) => onChange(v === ALL ? undefined : v)}>
      <SelectTrigger size="sm" className={className} aria-label={label}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{all}</SelectItem>
        {options.map((option) => (
          <SelectItem key={option} value={option}>
            {option}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

// Every quality filter in one menu. It stays open, so several can be set at once.
function QualityMenu({
  value,
  onChange,
}: {
  value: QualityFilter
  onChange: (key: FilterGroup["key"], value: string | undefined) => void
}) {
  const chosen = QUALITY.flatMap((g) => g.options.filter(([v]) => v === value[g.key]))
  const label = ["Quality", chosen.map(([, name]) => name).join(", ")].filter(Boolean).join(": ")
  // The label the menu opened with, null while it is closed. A label that grows under
  // an open menu would move the menu away from the pointer.
  const [openLabel, setOpenLabel] = useState<string | null>(null)
  return (
    <DropdownMenu onOpenChange={(open) => setOpenLabel(open ? label : null)}>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="max-w-full text-sm font-normal">
          <span className="truncate">{openLabel ?? label}</span>
          <ChevronDownIcon className="text-muted-foreground" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-48">
        {QUALITY.map((g) => (
          <DropdownMenuRadioGroup
            key={g.key}
            aria-label={g.label}
            value={value[g.key] ?? ALL}
            onValueChange={(v) => onChange(g.key, v === ALL ? undefined : v)}
          >
            <DropdownMenuLabel>{g.label}</DropdownMenuLabel>
            {[[ALL, g.all], ...g.options].map(([v, name]) => (
              <DropdownMenuRadioItem key={v} value={v} onSelect={(e) => e.preventDefault()}>
                {name}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

// A column header that sorts: the most first, then the least.
function SortHead({
  label,
  orders: [most, least],
  order,
  onOrder,
  className,
}: {
  label: string
  orders: [VideoOrder, VideoOrder]
  order: VideoOrder
  onOrder: (order: VideoOrder) => void
  className: string
}) {
  const sorted = order === most ? "descending" : order === least ? "ascending" : undefined
  const Arrow = sorted === "ascending" ? ArrowUpIcon : ArrowDownIcon
  return (
    <TableHead className={className} aria-sort={sorted}>
      <button
        type="button"
        className="inline-flex items-center gap-1 hover:underline"
        onClick={() => onOrder(order === most ? least : most)}
      >
        {label}
        {sorted && <Arrow className="size-3.5" />}
      </button>
    </TableHead>
  )
}

interface VideoListProps {
  videos: Video[]
  total: number
  channelNames: Map<string, string>
  progress: Map<string, number>
  order: VideoOrder
  onOrder: (order: VideoOrder) => void
}

function VideoStack({ videos, channelNames, progress }: VideoListProps) {
  return (
    <StackedList label="Videos" empty="No videos.">
      {videos.map((v) => (
        <StackedRow
          key={v.id}
          title={
            <Link className="hover:underline" to={videoHref(v.id)}>
              {v.title || v.id}
            </Link>
          }
          state={<StateBadge video={v} percent={progress.get(v.id)} />}
          status={`${formatUploadDate(v.upload_date)}, ${formatDuration(v.duration)}`}
          note={[
            channelNames.get(v.channel_id) ?? v.channel_id,
            v.type,
            videoQuality(v),
            v.size_bytes !== null && formatBytes(v.size_bytes),
          ]
            .filter(Boolean)
            .join(", ")}
        />
      ))}
    </StackedList>
  )
}

function VideoTable({ videos, total, channelNames, progress, order, onOrder }: VideoListProps) {
  const navigate = useNavigate()
  const sort = { order, onOrder }
  return (
    <Table className="min-w-4xl table-fixed">
      <TableHeader className="bg-muted">
        <TableRow>
          <TableHead>Title ({formatCount(total)})</TableHead>
          <TableHead className="w-33">State</TableHead>
          <TableHead className="w-28 @5xl/main:w-40 @7xl/main:w-64">Channel</TableHead>
          <TableHead className="w-19">Type</TableHead>
          <SortHead label="Uploaded" orders={UPLOADED} {...sort} className="w-26" />
          <SortHead label="Duration" orders={DURATION} {...sort} className="w-24 text-right" />
          <TableHead className="w-32">Quality</TableHead>
          <SortHead label="Size" orders={SIZE} {...sort} className="w-22 text-right" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {videos.map((v) => {
          const channelName = channelNames.get(v.channel_id)
          return (
            <TableRow
              key={v.id}
              className="cursor-pointer"
              onClick={(e) => {
                // The title and channel links navigate on their own.
                if ((e.target as HTMLElement).closest("a")) return
                navigate(videoHref(v.id))
              }}
            >
              <TableCell className="font-medium">
                <Link
                  className="block truncate hover:underline"
                  title={v.title}
                  to={videoHref(v.id)}
                >
                  {v.title || v.id}
                </Link>
              </TableCell>
              <TableCell>
                <StateBadge video={v} percent={progress.get(v.id)} />
              </TableCell>
              <TableCell>
                {channelName === undefined ? (
                  <span className="block truncate" title={v.channel_id}>
                    {v.channel_id}
                  </span>
                ) : (
                  <Link
                    className="block truncate hover:underline"
                    title={channelName}
                    to={channelHref(v.channel_id)}
                  >
                    {channelName}
                  </Link>
                )}
              </TableCell>
              <TableCell>{v.type}</TableCell>
              <TableCell className="tabular-nums">{formatUploadDate(v.upload_date)}</TableCell>
              <TableCell className="text-right tabular-nums">
                {formatDuration(v.duration)}
              </TableCell>
              <TableCell className="truncate" title={fullQuality(v) || undefined}>
                {videoQuality(v)}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {v.size_bytes !== null && formatBytes(v.size_bytes)}
              </TableCell>
            </TableRow>
          )
        })}
        {videos.length === 0 && (
          <TableRow>
            <TableCell colSpan={8} className="h-24 text-center">
              No videos.
            </TableCell>
          </TableRow>
        )}
      </TableBody>
    </Table>
  )
}

export function VideosPage() {
  const [params, setParams] = useSearchParams()
  const { type, state, channelId, channelName, listedBy, quality, order } = parseFilters(params)
  const { term: q, inputProps } = useSearchText()
  const [pageNo, setPage] = usePageParam()
  const isMobile = useIsMobile()

  const channels = useQuery({ queryKey: queryKeys.channels(), queryFn: api.channels })
  const videos = useQuery({
    queryKey: queryKeys.videos({
      q,
      type,
      state,
      channelId,
      channelNameParam: channelName,
      listedBy,
      ...quality,
      order,
      page: pageNo,
    }),
    queryFn: () =>
      api.videos({
        q,
        type,
        state,
        channel_id: channelId,
        channel_name: channelName,
        listed_by: listedBy,
        ...quality,
        premium: quality.premium === undefined ? undefined : quality.premium === "true",
        order,
        limit: PAGE_SIZE,
        offset: (pageNo - 1) * PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
    // Turns a finished download's row to its new state.
    refetchInterval: (query) =>
      query.state.data?.items.some((v) => v.state === "downloading")
        ? IDLE_REFETCH_MS
        : retryFailedMs(query),
  })
  const progress = useProgress(videos.data?.items)
  const channelNames = new Map(channels.data?.map((c) => [c.id, c.name]))
  const byId = channelId ?? listedBy
  const total = shownData(videos)?.total

  function update(changes: Record<string, string | undefined>) {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(changes)) {
      if (value === undefined) next.delete(key)
      else next.set(key, value)
    }
    next.delete("page")
    setParams(next)
  }
  const sortBy = (next: VideoOrder) => update({ order: next === DEFAULT_ORDER ? undefined : next })

  const filters = (
    <div className={cn("flex flex-wrap items-center gap-2", isMobile && "w-full")}>
      <Input {...inputProps} placeholder="Search titles" className="h-8 w-full sm:w-56" />
      <FilterSelect
        label="Type"
        all="All types"
        value={type}
        options={TYPES}
        onChange={(v) => update({ type: v })}
        className="w-32"
      />
      <FilterSelect
        label="Channel"
        all="All channels"
        value={channelName ?? (byId && channelNames.get(byId))}
        options={[...new Set(channelNames.values())]}
        onChange={(v) => update({ channel_name: v, channel_id: undefined, listed_by: undefined })}
        className="w-48"
      />
      <FilterSelect
        label="State"
        all="All states"
        value={state}
        options={STATES}
        onChange={(v) => update({ state: v })}
        className="w-36"
      />
      <QualityMenu value={quality} onChange={(key, v) => update({ [key]: v })} />
      {/* The rows of a phone have no column headers to sort by. */}
      {isMobile && (
        <Select value={order} onValueChange={(v) => sortBy(v as VideoOrder)}>
          <SelectTrigger size="sm" className="w-36" aria-label="Sort">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {ORDERS.map((o) => (
              <SelectItem key={o} value={o}>
                {ORDER_LABEL[o]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
    </div>
  )
  const List = isMobile ? VideoStack : VideoTable

  return (
    <Page>
      <PageSection
        title={isMobile && total !== undefined ? `Videos (${formatCount(total)})` : "Videos"}
        actions={filters}
      >
        <QueryState query={videos}>
          {(page) => (
            <>
              <List
                videos={page.items}
                total={page.total}
                channelNames={channelNames}
                progress={progress}
                order={order}
                onOrder={sortBy}
              />
              <Pagination
                page={pageNo}
                total={page.total}
                pageSize={PAGE_SIZE}
                onPage={setPage}
                label="Video pages"
              />
            </>
          )}
        </QueryState>
      </PageSection>
    </Page>
  )
}
