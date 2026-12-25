import { Link } from "react-router"

import { Clock } from "@/components/clock"
import { type Job } from "@/lib/api"
import { STEP_LABELS } from "@/lib/channel"
import { formatBytes, formatDuration } from "@/lib/format"
import { cn } from "@/lib/utils"

function ProgressLine({ job }: { job: Job }) {
  const p = job.progress
  if (!p)
    return (
      <p className="text-xs text-muted-foreground">
        Preparing. Metadata, subtitles and the chat replay come before the media.
      </p>
    )
  if ("step" in p) return <p className="text-xs text-muted-foreground">{STEP_LABELS[p.step]}</p>
  const parts = [
    p.pct !== null ? `${p.pct.toFixed(1)}%` : null,
    p.done !== null && p.total !== null ? `${formatBytes(p.done)} of ${formatBytes(p.total)}` : null,
    p.done !== null && p.total === null ? formatBytes(p.done) : null,
    p.speed !== null ? `${formatBytes(p.speed)}/s` : null,
    p.eta !== null ? `ETA ${formatDuration(p.eta)}` : null,
    p.format ? `format ${p.format}` : null,
  ].filter(Boolean)
  return (
    <div className="flex flex-col gap-1">
      <div
        className="h-2 w-full overflow-hidden rounded-full bg-muted"
        role="progressbar"
        aria-valuenow={p.pct ?? undefined}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div className="h-full bg-primary transition-[width]" style={{ width: `${p.pct ?? 0}%` }} />
      </div>
      <p className="text-xs text-muted-foreground tabular-nums">{parts.join(" · ")}</p>
    </div>
  )
}

// A replace downloads only these formats for a video already stored.
export function ReplaceLabel({ job }: { job: Job }) {
  return (
    <span className="shrink-0 text-xs text-muted-foreground">replace {job.format_id}</span>
  )
}

export function JobTitle({ job, className }: { job: Job; className?: string }) {
  if (!job.video_id) return <span className={className}>Job {job.id}</span>
  return (
    <Link
      className={cn("hover:underline", className)}
      title={job.title ?? job.video_id}
      to={`/videos/${encodeURIComponent(job.video_id)}`}
    >
      {job.title ?? job.video_id}
    </Link>
  )
}

export function ChannelLink({ job }: { job: Job }) {
  if (!job.channel_id) return null
  const name = job.channel_name ?? job.channel_id
  return (
    <Link
      className="hover:underline"
      title={name}
      to={`/channels/${encodeURIComponent(job.channel_id)}`}
    >
      {name}
    </Link>
  )
}

// `withChannel` names the video's uploader, for a list that spans channels.
export function RunningJob({ job, withChannel = false }: { job: Job; withChannel?: boolean }) {
  return (
    <li className="flex flex-col gap-2 p-3">
      <div className="flex flex-col gap-0.5">
        <div className="flex items-baseline gap-2">
          <JobTitle job={job} className="min-w-0 truncate font-medium" />
          {job.kind === "replace" && <ReplaceLabel job={job} />}
        </div>
        <div className="text-xs text-muted-foreground tabular-nums wrap-anywhere">
          {withChannel && job.channel_id && (
            <>
              <ChannelLink job={job} />,{" "}
            </>
          )}
          started <Clock iso={job.started_at} />
        </div>
      </div>
      <ProgressLine job={job} />
    </li>
  )
}
