import { Fragment, useRef, useState, type MouseEvent, type ReactNode } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"

import { Clock } from "@/components/clock"
import { DetailsButton } from "@/components/details-button"
import { ChannelLink, JobTitle, ReplaceLabel } from "@/components/job-row"
import { ErrorBox } from "@/components/query-state"
import { StackedList, StackedRow } from "@/components/stacked-list"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useDismiss } from "@/hooks/use-dismiss"
import { useIsStacked } from "@/hooks/use-mobile"
import { recorderOf } from "@/hooks/use-pods"
import { mutations, type Job, type JobState, type MissReason, type Pods } from "@/lib/api"
import { JOB_STATES, jobStateVariant } from "@/lib/channel"
import { formatClock, formatDateTime, formatLength } from "@/lib/format"
import { nextText } from "@/lib/next-event"
import { queryKeys } from "@/lib/query-keys"
import { cn } from "@/lib/utils"

const MISS_REASON_LABEL: Record<MissReason, string> = {
  dvr_off: "DVR off",
  ended_before_detection: "ended before detection",
  recorder_failed: "recorder failed",
}

// A succeeded or cancelled job's log_tail explains no failure.
function failureReason(job: Job): string | null {
  if (job.state !== "failed" && job.state !== "missed" && job.state !== "interrupted") return null
  const reasons = [job.miss_reason && MISS_REASON_LABEL[job.miss_reason], job.reason]
  return reasons.filter(Boolean).join(": ") || null
}

// The opened row holds what the closed one has no room for: every time of an ended
// job or of one that waits, the log, and Dismiss.
function hasDetails(job: Job) {
  return job.finished_at !== null || job.dismissable || job.deferred_until !== null
}

const detailsLabel = (job: Job) => `Details of ${job.title ?? job.video_id ?? job.id}`

export function JobStateCounts({ jobs }: { jobs: Job[] }) {
  const counts = new Map<JobState, number>()
  for (const job of jobs) counts.set(job.state, (counts.get(job.state) ?? 0) + 1)
  return (
    <div className="flex flex-wrap gap-2 border-b p-3 text-sm">
      <span className="text-muted-foreground">Last {jobs.length} job(s):</span>
      {JOB_STATES.filter((s) => counts.has(s)).map((s) => (
        <Badge key={s} variant={jobStateVariant(s)}>
          {s} {counts.get(s)}
        </Badge>
      ))}
    </div>
  )
}

// A record job not started yet shows its announced start, dimmed.
function LiveStart({ job }: { job: Job }) {
  const title = [
    job.scheduled_at && `Scheduled ${formatDateTime(job.scheduled_at)}`,
    `Detected ${formatDateTime(job.created_at)}`,
    job.started_at && `Started ${formatDateTime(job.started_at)}`,
  ]
    .filter(Boolean)
    .join("\n")
  return (
    <span title={title} className={job.started_at ? undefined : "text-muted-foreground"}>
      {formatClock(job.started_at ?? job.scheduled_at)}
    </span>
  )
}

function liveLength(job: Job): string {
  if (!job.started_at) return "-"
  const end = job.finished_at ? Date.parse(job.finished_at) : Date.now()
  return formatLength((end - Date.parse(job.started_at)) / 1000)
}

function recorderAlerts(pods: Pods | undefined, jobId: number): string {
  const recorder = recorderOf(pods, jobId)
  if (!recorder) return ""
  return [
    recorder.status === "failed" && "failed",
    recorder.restarts > 0 &&
      `${recorder.restarts} ${recorder.restarts === 1 ? "retry" : "retries"}`,
  ]
    .filter(Boolean)
    .join(", ")
}

// The recorder Job's number is the record job's id. A missing Job is one not made
// yet or one the TTL removed, so only a retry or a failure is worth a word.
function RecorderCell({ pods, jobId }: { pods: Pods | undefined; jobId: number }) {
  const recorder = recorderOf(pods, jobId)
  if (!recorder) return <span className="text-muted-foreground">-</span>
  const alerts = recorderAlerts(pods, jobId)
  return (
    <span title={recorder.name}>
      {jobId}
      {alerts && <span className="ml-2 text-destructive">{alerts}</span>}
    </span>
  )
}

function StateBadge({ job }: { job: Job }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-2">
      <Badge variant={jobStateVariant(job.state)}>{job.state}</Badge>
      {job.attempts > 1 && (
        <span className="text-xs text-muted-foreground" title={`${job.attempts} attempts`}>
          ×{job.attempts}
        </span>
      )}
    </span>
  )
}

interface JobListProps {
  // Names the list for a screen reader.
  label: string
  jobs: Job[]
  // Record jobs, whose start, length and recorder Job show too.
  live?: boolean
  // Names each video's uploader, for a list that spans channels.
  withChannel?: boolean
  // The recorder Jobs of a live list.
  pods?: Pods
  empty?: string
}

interface JobRowsProps extends JobListProps {
  // The ids of the opened rows.
  open: Set<number>
  onToggle: (id: number) => void
  retryButton: (job: Job) => ReactNode
  details: (job: Job) => ReactNode
}

// One page of jobs, as a table, or as stacked rows where the table does not fit.
export function JobList(props: JobListProps) {
  const isStacked = useIsStacked()
  const queryClient = useQueryClient()
  // Polls skip a video past its attempts for days, so a failure is retried by hand.
  const retry = useMutation({
    mutationFn: mutations.retryJob,
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.jobs() }),
  })
  const dismiss = useDismiss()
  // Held here, so a row stays open when the width swaps the layout.
  const [open, setOpen] = useState<Set<number>>(new Set())
  function toggle(id: number) {
    const next = new Set(open)
    if (!next.delete(id)) next.add(id)
    setOpen(next)
  }
  const root = useRef<HTMLDivElement>(null)
  // The details buttons of the row that holds `button` and of the row after it.
  function openersFrom(button: HTMLElement) {
    const openers = [
      ...(root.current?.querySelectorAll<HTMLElement>("button[aria-expanded]") ?? []),
    ]
    const own = openers.findIndex(
      (o) =>
        o.parentElement?.contains(button) ||
        document.getElementById(o.getAttribute("aria-controls") ?? "")?.contains(button),
    )
    return { own: openers[own], next: openers[own + 1] }
  }
  // A finished action disables or removes its button, which drops the focus to the
  // page. The first target still in the list takes it, else the list, unless the
  // user has moved on. React Query renders a refetch in a timeout of its own, so
  // only a later one sees which rows are left.
  function refocus(button: HTMLElement, targets: (HTMLElement | undefined)[]) {
    setTimeout(() => {
      const at = document.activeElement
      if (at !== document.body && at !== button) return
      const target = targets.find((t) => t?.isConnected) ?? root.current
      target?.focus()
    })
  }
  function onDismiss(job: Job, button: HTMLElement) {
    const { own, next } = openersFrom(button)
    dismiss.mutate([{ kind: job.dismiss_kind, key: String(job.id) }], {
      onSettled: (_, error) => refocus(button, error ? [own, next] : [next]),
    })
  }
  function onRetry(job: Job, button: HTMLElement) {
    const { own, next } = openersFrom(button)
    retry.mutate(job.id, { onSettled: () => refocus(button, [own, next]) })
  }
  const rows: JobRowsProps = {
    ...props,
    open,
    onToggle: toggle,
    retryButton: (j) =>
      j.retry_now && (
        <Button
          size="sm"
          variant="outline"
          disabled={retry.isPending}
          onClick={(e) => onRetry(j, e.currentTarget)}
        >
          Retry now
        </Button>
      ),
    details: (j) => (
      <JobDetails
        job={j}
        withChannel={props.withChannel}
        busy={dismiss.isPending}
        onDismiss={(button) => onDismiss(j, button)}
      />
    ),
  }
  return (
    <div
      ref={root}
      role="group"
      aria-label={`${props.label} jobs`}
      tabIndex={-1}
      className="outline-none"
    >
      {retry.error && <ErrorBox error={retry.error} />}
      {dismiss.error && <ErrorBox error={dismiss.error} />}
      {isStacked ? <JobStack {...rows} /> : <JobTable {...rows} />}
    </div>
  )
}

function JobDetails({
  job,
  withChannel,
  busy,
  onDismiss,
}: {
  job: Job
  withChannel?: boolean
  busy: boolean
  onDismiss: (button: HTMLElement) => void
}) {
  const reason = failureReason(job)
  return (
    <div className="flex flex-col gap-2">
      {reason && <p className="text-sm font-medium wrap-anywhere">{reason}</p>}
      {reason && job.log_tail && (
        <pre className="max-h-60 overflow-auto rounded bg-muted p-2 text-xs whitespace-pre-wrap break-all">
          {job.log_tail}
        </pre>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-muted-foreground tabular-nums wrap-anywhere">
          {withChannel && job.channel_id && (
            <>
              <ChannelLink job={job} />,{" "}
            </>
          )}
          queued <Clock iso={job.created_at} />, started <Clock iso={job.started_at} />, finished{" "}
          <Clock iso={job.finished_at} />
        </span>
        {job.dismissable && (
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={(e) => onDismiss(e.currentTarget)}
          >
            Dismiss
          </Button>
        )}
      </div>
    </div>
  )
}

// A failure's reason, or whose video it is, then the row's one time.
function JobText({
  job,
  withChannel,
  live,
}: {
  job: Job
  withChannel?: boolean
  live?: boolean
}) {
  const reason = failureReason(job)
  return (
    <>
      {reason
        ? `${reason}, `
        : withChannel &&
          job.channel_id && (
            <>
              {/* A long name is cut, so the time after it stays in sight. */}
              <span className="inline-block max-w-full truncate align-bottom">
                <ChannelLink job={job} />,
              </span>{" "}
            </>
          )}
      <span className="tabular-nums">
        {live && (job.started_at || job.scheduled_at) ? (
          <>
            <LiveStart job={job} />
            {job.started_at && `, ${liveLength(job)} long`}
          </>
        ) : job.state === "queued" && job.deferred_until ? (
          <>
            waits until <Clock iso={job.deferred_until} />
          </>
        ) : (
          <Clock iso={job.finished_at ?? job.created_at} />
        )}
      </span>
      {job.dismissed && ", dismissed"}
    </>
  )
}

function JobStack({
  label,
  jobs,
  live,
  withChannel,
  pods,
  empty,
  open,
  onToggle,
  retryButton,
  details,
}: JobRowsProps) {
  return (
    <StackedList label={label} empty={empty}>
      {jobs.map((j) => {
        const next = nextText(j)
        const alerts = recorderAlerts(pods, j.id)
        return (
          <StackedRow
            key={j.id}
            title={<JobTitle job={j} />}
            state={<StateBadge job={j} />}
            status={<JobText job={j} withChannel={withChannel} live={live} />}
            action={retryButton(j)}
            note={
              (next || alerts || j.kind === "replace") && (
                <>
                  {next && <div className="text-sm">{next}</div>}
                  {j.kind === "replace" && <ReplaceLabel job={j} />}
                  {alerts && <div className="text-destructive">recorder {alerts}</div>}
                </>
              )
            }
            details={hasDetails(j) ? details(j) : undefined}
            detailsLabel={detailsLabel(j)}
            open={open.has(j.id)}
            onToggle={() => onToggle(j.id)}
          />
        )
      })}
    </StackedList>
  )
}

function JobTable({
  label,
  jobs,
  live,
  withChannel,
  pods,
  empty,
  open,
  onToggle,
  retryButton,
  details,
}: JobRowsProps) {
  const columns = live ? 8 : 4
  return (
    // Fixed widths outside the title, so the queued and finished tables of one
    // page line up whatever their rows hold.
    <Table
      aria-label={label}
      className={cn("table-fixed", live ? "min-w-4xl" : "min-w-2xl")}
    >
      <TableHeader className="bg-muted">
        <TableRow>
          <TableHead>Video</TableHead>
          {live && <TableHead className="w-28">Channel</TableHead>}
          <TableHead className="w-28">State</TableHead>
          <TableHead className={live ? "w-52" : "w-2/5"}>Details</TableHead>
          {live && (
            <>
              <TableHead className="w-28">Start</TableHead>
              <TableHead className="w-16 text-right">Length</TableHead>
              <TableHead className="w-24">Recorder</TableHead>
            </>
          )}
          <TableHead className={live ? "w-12" : "w-36"}>
            <span className="sr-only">Actions</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {jobs.length === 0 && (
          <TableRow>
            <TableCell colSpan={columns} className="text-center text-muted-foreground">
              {empty}
            </TableCell>
          </TableRow>
        )}
        {jobs.map((j) => {
          const expandable = hasDetails(j)
          const expanded = expandable && open.has(j.id)
          const detailsId = `job-${j.id}-details`
          const reason = failureReason(j)
          const next = nextText(j)
          // A click on the row opens it too.
          function onRowClick(e: MouseEvent) {
            if (!(e.target as HTMLElement).closest("a, button")) onToggle(j.id)
          }
          return (
            <Fragment key={j.id}>
              <TableRow
                className={expandable ? "cursor-pointer" : undefined}
                onClick={expandable ? onRowClick : undefined}
              >
                <TableCell>
                  <div className="flex items-baseline gap-2">
                    <JobTitle job={j} className="min-w-0 truncate" />
                    {j.kind === "replace" && <ReplaceLabel job={j} />}
                  </div>
                </TableCell>
                {live && (
                  <TableCell className="truncate">
                    <ChannelLink job={j} />
                  </TableCell>
                )}
                <TableCell>
                  <StateBadge job={j} />
                </TableCell>
                <TableCell className="whitespace-normal">
                  <div className="line-clamp-3 wrap-anywhere" title={reason ?? undefined}>
                    {live ? reason : <JobText job={j} withChannel={withChannel} />}
                    {live && j.dismissed && " (dismissed)"}
                  </div>
                  {next && <div className="text-muted-foreground">{next}</div>}
                </TableCell>
                {live && (
                  <>
                    <TableCell className="truncate tabular-nums">
                      <LiveStart job={j} />
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{liveLength(j)}</TableCell>
                    <TableCell className="whitespace-normal tabular-nums">
                      <RecorderCell pods={pods} jobId={j.id} />
                    </TableCell>
                  </>
                )}
                <TableCell>
                  <div className="flex items-center justify-end gap-1">
                    {retryButton(j)}
                    {expandable && (
                      <DetailsButton
                        label={detailsLabel(j)}
                        open={expanded}
                        controls={detailsId}
                        onToggle={() => onToggle(j.id)}
                      />
                    )}
                  </div>
                </TableCell>
              </TableRow>
              {expanded && (
                <TableRow id={detailsId} className="hover:bg-transparent">
                  <TableCell colSpan={columns} className="whitespace-normal">
                    {details(j)}
                  </TableCell>
                </TableRow>
              )}
            </Fragment>
          )
        })}
      </TableBody>
    </Table>
  )
}
