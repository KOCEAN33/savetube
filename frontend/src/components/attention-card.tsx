import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { Link } from "react-router"

import { Clock } from "@/components/clock"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { useDismiss } from "@/hooks/use-dismiss"
import { api, type AttentionCause, type AttentionEntry } from "@/lib/api"
import { IDLE_REFETCH_MS } from "@/lib/constants"
import { queryKeys } from "@/lib/query-keys"

const SHOWN = 10

const CAUSE_LABEL: Record<AttentionCause, string> = {
  needs_member: "no member cookie",
  gone: "gone from YouTube",
  archive_failed: "download failed",
  record_failed: "recording failed",
  replace_failed: "replace failed",
  encode_failed: "encode failed",
  held: "replace held",
  source_failing: "poll failing",
  cookie_signed_out: "cookie signed out",
}

const LIST_PAGE: Partial<Record<AttentionCause, string>> = {
  needs_member: "/settings",
  record_failed: "/live",
  encode_failed: "/encode",
}

function target({ cause, items }: AttentionEntry): string {
  const [item] = items
  if (items.length > 1) return LIST_PAGE[cause] ?? "/downloads"
  if (item.video_id) return `/videos/${encodeURIComponent(item.video_id)}`
  if (item.channel_id) return `/channels/${encodeURIComponent(item.channel_id)}`
  return "/settings"
}

function dismissals({ items }: AttentionEntry) {
  return items.map(({ kind, key }) => ({ kind, key }))
}

function AttentionLine({
  entry,
  onDismiss,
  dismissing,
}: {
  entry: AttentionEntry
  onDismiss: () => void
  dismissing: boolean
}) {
  const { cause, detail, items } = entry
  const title = items.length === 1 ? items[0].title : `${items.length} videos`
  const channelName = items.length === 1 ? items[0].channel_name : null
  return (
    <li className="flex min-h-11 min-w-0 items-center gap-2 px-3 py-1 text-sm">
      <Badge variant={cause === "held" ? "outline" : "destructive"} className="shrink-0">
        {CAUSE_LABEL[cause]}
      </Badge>
      <Link className="min-w-0 truncate font-medium hover:underline" title={title} to={target(entry)}>
        {title}
      </Link>
      {channelName && (
        <span className="max-w-40 shrink-0 truncate text-xs text-muted-foreground" title={channelName}>
          {channelName}
        </span>
      )}
      {detail && (
        <span
          className="min-w-0 truncate text-xs text-muted-foreground"
          title={entry.log_tail ?? detail}
        >
          {detail}
        </span>
      )}
      <span className="ml-auto shrink-0 text-xs text-muted-foreground">
        <Clock iso={entry.at} />
      </span>
      {entry.dismissable && (
        <Button
          variant="ghost"
          size="sm"
          className="shrink-0"
          aria-label={`Dismiss ${CAUSE_LABEL[cause]}: ${title}`}
          disabled={dismissing}
          onClick={onDismiss}
        >
          Dismiss
        </Button>
      )}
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

  const rows = entries.data ?? []
  if (rows.length === 0) return null
  const dismissable = rows.filter((i) => i.dismissable)
  const shown = all ? rows : rows.slice(0, SHOWN)

  return (
    <Card className="gap-0 py-0">
      <CardHeader className="border-b py-4">
        <CardTitle>Needs attention</CardTitle>
        <CardDescription>
          {rows.length} {rows.length === 1 ? "item" : "items"}
        </CardDescription>
        {dismissable.length > 0 && (
          <CardAction>
            <Button
              variant="outline"
              size="sm"
              disabled={dismiss.isPending}
              onClick={() => dismiss.mutate(dismissable.flatMap(dismissals))}
            >
              Dismiss all
            </Button>
          </CardAction>
        )}
        {dismiss.error && <p className="text-xs text-destructive">{dismiss.error.message}</p>}
      </CardHeader>
      <CardContent className="px-0">
        <ul className="flex flex-col divide-y">
          {shown.map((i) => (
            <AttentionLine
              key={`${i.items[0].kind}:${i.items[0].key}`}
              entry={i}
              dismissing={dismiss.isPending}
              onDismiss={() => dismiss.mutate(dismissals(i))}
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
