import { useQuery } from "@tanstack/react-query"
import { useState, type ReactNode } from "react"
import { Link } from "react-router"

import { Clock } from "@/components/clock"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useDismiss } from "@/hooks/use-dismiss"
import { api, type AttentionCause, type AttentionEntry } from "@/lib/api"
import { IDLE_REFETCH_MS } from "@/lib/constants"
import { formatCount } from "@/lib/format"
import { queryKeys } from "@/lib/query-keys"

const SHOWN = 10

// What `detail` holds for a missed recording. Any other detail is an error text.
const MISSED: Record<string, string> = {
  "ended before detection": "Ended before detection",
  "dvr off": "DVR was off",
  "recorder failed": "The recorder failed",
}

// The causes whose every item has its own action.
const APART: AttentionCause[] = ["held", "source_failing", "cookie_signed_out"]

const NOT_RECORDED = "Not recorded"
const NEVER_STARTED = "Nothing to record"

function recordingReason({ detail, items }: AttentionEntry): string {
  const reason = detail === null ? undefined : MISSED[detail]
  // The one miss without a reason of its own is a stream that never started.
  return reason ?? (items[0].job_state === "missed" ? NEVER_STARTED : NOT_RECORDED)
}

// What a line stands for. It outlives a new failure, so the line keeps the focus.
function lineKey(entry: AttentionEntry): string {
  const { cause, items } = entry
  if (APART.includes(cause)) return `${cause}:${items[0].key}`
  return cause === "record_failed" ? `${cause}:${recordingReason(entry)}` : cause
}

// The API groups by the raw reason, which a line does not show, so entries that
// would read the same become one.
function mergeEntries(entries: AttentionEntry[]): [string, AttentionEntry][] {
  const lines = new Map<string, AttentionEntry>()
  for (const entry of entries) {
    const key = lineKey(entry)
    const newer = lines.get(key)
    lines.set(key, newer ? { ...newer, items: [...newer.items, ...entry.items] } : entry)
  }
  return [...lines]
}

interface Line {
  what: string
  badge: string
  // A loss that nothing repairs, so its badge is quieter.
  lost?: boolean
  action: ReactNode
  to: string
}

function describe(entry: AttentionEntry): Line {
  const { cause, at, items } = entry
  const [{ title, video_id, channel_id, channel_name }] = items
  // One video can fail more than once, and these two causes count videos.
  const total =
    cause === "needs_member" || cause === "gone"
      ? new Set(items.map((i) => i.video_id)).size
      : items.length
  const one = total === 1
  const count = formatCount(total)
  const failed = items.every((i) => i.job_state === "failed")
  // Downloads has no Retry for a run cut short, or once a later run was cancelled.
  const verb = items.every((i) => i.retryable) ? "Retry" : "See"
  const them = one ? "it" : "them"
  const channelPage = `/channels/${encodeURIComponent(channel_id ?? "")}?tab=settings`
  const videoPage = `/videos/${encodeURIComponent(video_id ?? "")}`
  switch (cause) {
    case "cookie_signed_out":
      return {
        what: `Cookie profile ${title} is signed out`,
        badge: "cookie",
        action: "Export its cookie file again",
        to: "/settings",
      }
    case "needs_member":
      return {
        what: one
          ? "1 members-only video has no member cookie"
          : `${count} members-only videos have no member cookie`,
        badge: "download",
        action: "Add a member cookie profile",
        // The channel page and Settings both list who is a member. Only Settings spans channels.
        to:
          channel_id && items.every((i) => i.channel_id === channel_id) ? channelPage : "/settings",
      }
    case "source_failing":
      return {
        what: `Poll failing: ${title}`,
        badge: "source",
        action: `Check the source on ${channel_name ?? "its channel page"}`,
        to: channelPage,
      }
    case "archive_failed":
      return {
        what: one ? `Download failed: ${title}` : `${count} downloads failed`,
        badge: "download",
        action: `${verb} ${them} on Downloads`,
        to: failed ? "/downloads?state=failed" : "/downloads",
      }
    case "replace_failed":
      return {
        what: one ? `Format replace failed: ${title}` : `${count} format replaces failed`,
        badge: "replace",
        action: one ? "Pick a format again" : `${verb} them on Downloads`,
        to: one ? videoPage : failed ? "/downloads?state=failed" : "/downloads",
      }
    case "encode_failed":
      return {
        what: one ? `Re-encode failed: ${title}` : `${count} re-encodes failed`,
        badge: "encode",
        action: `Requeue ${them} on Encode`,
        to: "/encode",
      }
    case "held":
      return {
        what: `Format replace held: ${title}`,
        badge: "replace",
        action: "Pick a format on the video page",
        to: videoPage,
      }
    case "record_failed": {
      const reason = recordingReason(entry)
      const [single, plural, happened] =
        reason === NEVER_STARTED
          ? ["Live stream", "live streams", "never started"]
          : ["Live recording", "live recordings", reason === NOT_RECORDED ? "failed" : "missed"]
      return {
        what: one ? `${single} ${happened}: ${title}` : `${count} ${plural} ${happened}`,
        badge: "recording",
        lost: true,
        action: (
          <>
            {reason}
            {at && (
              <>
                , {!one && "last "}
                <Clock iso={at} />
              </>
            )}
          </>
        ),
        to: "/live",
      }
    }
    case "gone":
      return {
        what: one ? `Lost to YouTube: ${title}` : `${count} videos lost to YouTube`,
        badge: "gone",
        lost: true,
        action: `See ${them} on Downloads`,
        to: failed ? "/downloads?resolved=show&state=failed" : "/downloads?resolved=show",
      }
  }
}

function dismissals({ items }: AttentionEntry) {
  return items.map(({ kind, key }) => ({ kind, key }))
}

// Laid out like StackedRow, but the text wraps in full: a line cut short would
// hide what happened.
function AttentionLine({
  entry,
  onDismiss,
  dismissing,
}: {
  entry: AttentionEntry
  onDismiss: () => void
  dismissing: boolean
}) {
  const { what, badge, lost, action, to } = describe(entry)
  return (
    <li className="flex flex-col gap-1 p-3">
      <Link className="font-medium wrap-anywhere hover:underline" to={to}>
        {what}
      </Link>
      <div className="flex min-h-7 flex-wrap items-center gap-x-2 gap-y-1">
        <Badge variant={lost ? "secondary" : "destructive"}>{badge}</Badge>
        <span className="min-w-0 flex-1 basis-20 text-muted-foreground wrap-anywhere">{action}</span>
        {entry.dismissable && (
          <Button
            variant="outline"
            size="sm"
            aria-label={`Dismiss: ${what}`}
            disabled={dismissing}
            onClick={onDismiss}
          >
            Dismiss
          </Button>
        )}
      </div>
    </li>
  )
}

// What fails or waits on the user outside the page that shows it, so one card
// replaces checking every page.
export function AttentionCard() {
  const [all, setAll] = useState(false)
  const entries = useQuery({
    queryKey: queryKeys.attention(),
    queryFn: api.attention,
    refetchInterval: IDLE_REFETCH_MS,
  })
  const dismiss = useDismiss()

  const rows = mergeEntries(entries.data ?? [])
  if (rows.length === 0) return null
  const shown = all ? rows : rows.slice(0, SHOWN)

  return (
    <Card className="gap-0 py-0">
      <CardHeader className="border-b py-4">
        <CardTitle>Needs attention</CardTitle>
        {dismiss.error && <p className="text-xs text-destructive">{dismiss.error.message}</p>}
      </CardHeader>
      <CardContent className="px-0">
        <ul aria-label="Needs attention" className="flex flex-col divide-y">
          {shown.map(([key, entry]) => (
            <AttentionLine
              key={key}
              entry={entry}
              dismissing={dismiss.isPending}
              onDismiss={() => dismiss.mutate(dismissals(entry))}
            />
          ))}
        </ul>
        {rows.length > SHOWN && (
          <Button variant="ghost" size="sm" className="m-2" onClick={() => setAll(!all)}>
            {all ? "Show fewer" : `Show ${rows.length - SHOWN} more`}
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
