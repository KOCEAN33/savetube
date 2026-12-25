import { Fragment, useId, useState, type MouseEvent } from "react"
import { flushSync } from "react-dom"
import {
  keepPreviousData,
  useIsMutating,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"
import { Link } from "react-router"

import { Clock } from "@/components/clock"
import { DetailsButton } from "@/components/details-button"
import { Pagination } from "@/components/pagination"
import { ErrorBox, Page, PageSection, QueryState } from "@/components/query-state"
import { SettingsForm } from "@/components/settings-form"
import { WordListEditor } from "@/components/source-words"
import { StackedList, StackedRow } from "@/components/stacked-list"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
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
import { usePageParam } from "@/hooks/use-page-param"
import {
  api,
  mutations,
  type Encode,
  type EncodeJob,
  type EncodePages,
  type EncodeSettingsIn,
  type EncodeState,
  type EncodeSummary,
  type EncodeTune,
} from "@/lib/api"
import { IDLE_REFETCH_MS, JOB_PAGE } from "@/lib/constants"
import { formatBytes, formatCount } from "@/lib/format"
import { shownData } from "@/lib/load-state"
import { queryKeys } from "@/lib/query-keys"

function encodeStateVariant(state: EncodeState) {
  if (state === "failed") return "destructive" as const
  if (state === "lost") return "warning" as const
  if (state === "succeeded") return "secondary" as const
  return "outline" as const
}

const TUNES: EncodeTune[] = ["hq", "uhq"]

interface OptionsForm {
  tune: EncodeTune
  cq: string
  // Empty keeps the source's frame rate.
  fps_cap: string
  still_fps_cap: string
  // Empty applies the FPS cap without measuring.
  motion_threshold: string
  still_words: string[]
  still_exclude_words: string[]
}

function toForm(e: Encode): OptionsForm {
  const cap = (v: number | null) => (v === null ? "" : String(v))
  return {
    tune: e.tune,
    cq: String(e.cq),
    fps_cap: cap(e.fps_cap),
    still_fps_cap: cap(e.still_fps_cap),
    motion_threshold: cap(e.motion_threshold),
    still_words: e.still_words,
    still_exclude_words: e.still_exclude_words,
  }
}

// A positive number field's value, null for empty, undefined when invalid.
function parseCap(value: string): number | null | undefined {
  if (value.trim() === "") return null
  const n = Number(value)
  return Number.isFinite(n) && n > 0 ? n : undefined
}

// The options as the backend takes them, or the message for the first rule the form breaks.
function toOptions(f: OptionsForm): Omit<EncodeSettingsIn, "enabled"> | string {
  const cq = Number(f.cq)
  if (f.cq.trim() === "" || !Number.isInteger(cq) || cq < 1 || cq > 63)
    return "CQ must be a whole number from 1 to 63."
  const fps_cap = parseCap(f.fps_cap)
  if (fps_cap === undefined) return "FPS cap must be a positive number, or empty."
  const still_fps_cap = parseCap(f.still_fps_cap)
  if (still_fps_cap === undefined) return "Still FPS cap must be a positive number, or empty."
  const motion_threshold = parseCap(f.motion_threshold)
  if (motion_threshold === undefined)
    return "Motion threshold must be a positive number, or empty."
  return {
    tune: f.tune,
    cq,
    fps_cap,
    still_fps_cap,
    motion_threshold,
    still_words: f.still_words,
    still_exclude_words: f.still_exclude_words,
  }
}

function settingsOf(e: Encode): EncodeSettingsIn {
  return {
    enabled: e.enabled,
    tune: e.tune,
    cq: e.cq,
    fps_cap: e.fps_cap,
    still_fps_cap: e.still_fps_cap,
    motion_threshold: e.motion_threshold,
    still_words: e.still_words,
    still_exclude_words: e.still_exclude_words,
  }
}

// The switch and the values on one line, and the form it opens. The switch saves
// on change, like the download pause. The values save with the form, so a
// half-typed number never queues a job.
function EncodeSettings({
  encode,
  load,
  save,
  store,
}: {
  encode: Encode
  load: () => Promise<Encode>
  save: (body: EncodeSettingsIn) => Promise<Encode>
  store: (saved: Encode) => void
}) {
  // Every page of the lists holds the settings, so a save covers them all.
  const queryKey = queryKeys.encodes()
  const queryClient = useQueryClient()
  const id = useId()
  const [open, setOpen] = useState(false)
  const toggle = useMutation({
    mutationKey: queryKey,
    mutationFn: async (enabled: boolean) => save({ ...settingsOf(await load()), enabled }),
    onSuccess: async (saved) => {
      await queryClient.cancelQueries({ queryKey })
      store(saved)
    },
  })
  const saving = useIsMutating({ mutationKey: queryKey }) > 0
  const fps = encode.fps_cap === null ? "source fps" : `${encode.fps_cap} fps`

  return (
    <div className="border-b">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
        <Switch
          id="encode-enabled"
          aria-label="Re-encoding"
          checked={encode.enabled}
          disabled={saving}
          onCheckedChange={(enabled) => toggle.mutate(enabled)}
        />
        <Label htmlFor="encode-enabled">Re-encoding is {encode.enabled ? "on" : "off"}</Label>
        <span className="text-sm text-muted-foreground tabular-nums">
          {encode.tune}, CQ {encode.cq}, {fps}
        </span>
        <Button
          size="sm"
          variant="outline"
          className="ml-auto"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen(!open)}
        >
          Edit settings
        </Button>
      </div>
      {toggle.isError && (
        <div className="px-4 pb-3">
          <ErrorBox error={toggle.error} />
        </div>
      )}
      <SettingsForm
        data={encode}
        toForm={toForm}
        toBody={(form, { enabled }) => {
          const options = toOptions(form)
          return typeof options === "string" ? options : { enabled, ...options }
        }}
        load={load}
        save={save}
        store={store}
        queryKey={queryKey}
      >
        {(form, change) => (
          // Folding hides the fields and keeps what they hold. The browser reports an
          // invalid field only where it shows, so a save opens them first.
          <div
            id={id}
            hidden={!open}
            className="border-t p-4"
            onInvalidCapture={() => flushSync(() => setOpen(true))}
          >
            <div className="flex max-w-3xl flex-col gap-4">
              <div className="flex flex-wrap items-end gap-4">
                <div className="flex flex-col gap-2">
                  <Label htmlFor="encode-tune">Tune</Label>
                  <Select
                    value={form.tune}
                    onValueChange={(tune) => change({ tune: tune as EncodeTune })}
                  >
                    <SelectTrigger id="encode-tune" className="w-24">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {TUNES.map((t) => (
                        <SelectItem key={t} value={t}>
                          {t}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="flex flex-col gap-2">
                  <Label htmlFor="encode-cq">CQ</Label>
                  <Input
                    id="encode-cq"
                    type="number"
                    min={1}
                    max={63}
                    step={1}
                    required
                    className="w-24"
                    value={form.cq}
                    onChange={(e) => change({ cq: e.target.value })}
                  />
                </div>
                <div className="flex flex-col gap-2">
                  <Label htmlFor="encode-fps-cap">FPS cap</Label>
                  <Input
                    id="encode-fps-cap"
                    type="number"
                    min={0}
                    step="any"
                    placeholder="source"
                    className="w-28"
                    value={form.fps_cap}
                    onChange={(e) => change({ fps_cap: e.target.value })}
                  />
                </div>
                <div className="flex flex-col gap-2">
                  <Label htmlFor="encode-still-fps-cap">Still FPS cap</Label>
                  <Input
                    id="encode-still-fps-cap"
                    type="number"
                    min={0}
                    step="any"
                    placeholder="source"
                    className="w-28"
                    value={form.still_fps_cap}
                    onChange={(e) => change({ still_fps_cap: e.target.value })}
                  />
                </div>
                <div className="flex flex-col gap-2">
                  <Label htmlFor="encode-motion-threshold">Motion threshold</Label>
                  <Input
                    id="encode-motion-threshold"
                    type="number"
                    min={0}
                    step="any"
                    placeholder="off"
                    className="w-28"
                    value={form.motion_threshold}
                    onChange={(e) => change({ motion_threshold: e.target.value })}
                  />
                </div>
              </div>
              <WordListEditor
                id="encode-still-words"
                label="Still words"
                hint="A title that contains any of these takes the still FPS cap."
                words={form.still_words}
                onChange={(still_words) => change({ still_words })}
              />
              <WordListEditor
                id="encode-still-exclude-words"
                label="Still exclude words"
                hint="A title that contains any of these never counts as still."
                words={form.still_exclude_words}
                onChange={(still_exclude_words) => change({ still_exclude_words })}
              />
            </div>
          </div>
        )}
      </SettingsForm>
    </div>
  )
}

function Stat({ label, value, detail }: { label: string; value: string; detail?: string[] }) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="text-2xl font-semibold tabular-nums">{value}</dd>
      {detail?.map((line) => (
        <dd key={line} className="text-xs text-muted-foreground tabular-nums">
          {line}
        </dd>
      ))}
    </div>
  )
}

function SummaryStats({ summary: s }: { summary: EncodeSummary }) {
  const detail: string[] = []
  if (s.source_bytes > 0)
    detail.push(
      `${Math.round((s.saved_bytes / s.source_bytes) * 100)}% of ${formatBytes(s.source_bytes)}`,
    )
  if (s.held_bytes > 0) detail.push(`${formatBytes(s.held_bytes)} held until originals expire`)
  return (
    <dl className="flex flex-wrap gap-x-14 gap-y-4 p-4">
      <Stat label="Space saved" value={formatBytes(s.saved_bytes)} detail={detail} />
      <Stat label="Waiting" value={formatCount(s.open)} />
      <Stat label="Failed" value={formatCount(s.failed)} />
    </dl>
  )
}

interface EncodeJobActions {
  busy: boolean
  onCancel: (id: number) => void
  onRequeue: (id: number) => void
  onDismiss: (id: number) => void
}

function JobLink({ job, className }: { job: EncodeJob; className: string }) {
  return (
    <Link className={className} title={job.title} to={`/videos/${encodeURIComponent(job.video_id)}`}>
      {job.title}
    </Link>
  )
}

function JobButtons({ job, busy, onCancel, onRequeue, onDismiss }: EncodeJobActions & { job: EncodeJob }) {
  return (
    <>
      {job.state === "queued" && (
        <Button size="sm" variant="outline" disabled={busy} onClick={() => onCancel(job.id)}>
          Cancel
        </Button>
      )}
      {job.state === "failed" && (
        <Button size="sm" variant="outline" disabled={busy} onClick={() => onRequeue(job.id)}>
          Requeue
        </Button>
      )}
      {job.state === "failed" && !job.dismissed && (
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => onDismiss(job.id)}>
          Dismiss
        </Button>
      )}
    </>
  )
}

function JobSizes({ job }: { job: EncodeJob }) {
  return (
    <>
      {formatBytes(job.source_size)} &rarr; {formatBytes(job.result_size)}
    </>
  )
}

function FailureDetails({ job }: { job: EncodeJob }) {
  return (
    <>
      <p className="mb-1 text-sm font-medium">{job.reason}</p>
      {job.log_tail && (
        <pre className="max-h-60 overflow-auto rounded bg-muted p-2 text-xs whitespace-pre-wrap break-all">
          {job.log_tail}
        </pre>
      )}
    </>
  )
}

const hasFailureReason = (job: EncodeJob) => job.state === "failed" && job.reason !== null

interface EncodeJobsProps extends EncodeJobActions {
  label: string
  jobs: EncodeJob[]
  empty: string
}

interface EncodeRowsProps extends EncodeJobsProps {
  // The ids of the opened rows.
  open: Set<number>
  onToggle: (id: number) => void
}

function EncodeJobs(props: EncodeJobsProps) {
  const isStacked = useIsStacked()
  // Outlives the layout swap, like the open rows of `JobList`.
  const [open, setOpen] = useState<Set<number>>(new Set())
  function toggle(id: number) {
    const next = new Set(open)
    if (!next.delete(id)) next.add(id)
    setOpen(next)
  }
  const Rows = isStacked ? EncodeJobsStack : EncodeJobsTable
  return <Rows {...props} open={open} onToggle={toggle} />
}

function EncodeJobsStack({ label, jobs, empty, open, onToggle, ...actions }: EncodeRowsProps) {
  return (
    <StackedList label={label} empty={empty}>
      {jobs.map((j) => (
        <StackedRow
          key={j.id}
          title={<JobLink job={j} className="hover:underline" />}
          state={<Badge variant={encodeStateVariant(j.state)}>{j.state}</Badge>}
          status={j.reason ?? <Clock iso={j.finished_at ?? j.created_at} />}
          action={<JobButtons job={j} {...actions} />}
          note={
            <span className="tabular-nums">
              <JobSizes job={j} />
              {j.reason && j.finished_at && (
                <>
                  , <Clock iso={j.finished_at} />
                </>
              )}
              {j.dismissed && ", dismissed"}
            </span>
          }
          details={hasFailureReason(j) ? <FailureDetails job={j} /> : undefined}
          detailsLabel={`Failure details of ${j.title}`}
          open={open.has(j.id)}
          onToggle={() => onToggle(j.id)}
        />
      ))}
    </StackedList>
  )
}

function EncodeJobsTable({ label, jobs, empty, open, onToggle, ...actions }: EncodeRowsProps) {
  const id = useId()
  const columns = 6
  return (
    <Table aria-label={label} className="min-w-4xl table-fixed">
      <TableHeader className="bg-muted">
        <TableRow>
          <TableHead>Video</TableHead>
          <TableHead className="w-36">State</TableHead>
          <TableHead className="w-44">Size</TableHead>
          <TableHead className="w-28">Queued</TableHead>
          <TableHead className="w-28">Finished</TableHead>
          <TableHead className="w-56" />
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
          // The button opens the reason and log_tail below the row, and so does a
          // click anywhere else on it.
          const expandable = hasFailureReason(j)
          const expanded = expandable && open.has(j.id)
          const detailsId = `${id}-${j.id}`
          return (
            <Fragment key={j.id}>
              <TableRow
                className={expandable ? "cursor-pointer" : undefined}
                onClick={
                  expandable
                    ? (e: MouseEvent) => {
                        if (!(e.target as HTMLElement).closest("a, button")) onToggle(j.id)
                      }
                    : undefined
                }
              >
                <TableCell className="w-full max-w-0 min-w-48">
                  <JobLink job={j} className="block truncate hover:underline" />
                </TableCell>
                <TableCell>
                  <Badge
                    variant={encodeStateVariant(j.state)}
                    title={j.reason ?? undefined}
                  >
                    {j.state}
                  </Badge>
                  {j.dismissed && (
                    <span className="ml-2 text-xs text-muted-foreground">dismissed</span>
                  )}
                </TableCell>
                <TableCell className="truncate tabular-nums">
                  <JobSizes job={j} />
                </TableCell>
                <TableCell className="truncate tabular-nums">
                  <Clock iso={j.created_at} />
                </TableCell>
                <TableCell className="truncate tabular-nums">
                  <Clock iso={j.finished_at} />
                </TableCell>
                <TableCell>
                  <div className="flex justify-end gap-2">
                    <JobButtons job={j} {...actions} />
                    {expandable && (
                      <DetailsButton
                        label={`Failure details of ${j.title}`}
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
                  <TableCell colSpan={columns} className="max-w-0 whitespace-normal">
                    <FailureDetails job={j} />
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

// Re-encoding on the external encoder: the settings on one line, the savings,
// the jobs that wait on the encoder or on a user, then the finished ones.
export function EncodePage() {
  const queryClient = useQueryClient()
  const [waitingPage, setWaitingPage] = usePageParam("qpage")
  const [finishedPage, setFinishedPage] = usePageParam("fpage")
  const pages: EncodePages = {
    open_offset: (waitingPage - 1) * JOB_PAGE,
    finished_offset: (finishedPage - 1) * JOB_PAGE,
    limit: JOB_PAGE,
  }
  const key = queryKeys.encode(waitingPage, finishedPage)
  // The interval shows jobs the scheduler and the encoder move.
  const encode = useQuery({
    queryKey: key,
    queryFn: () => api.encode(pages),
    placeholderData: keepPreviousData,
    refetchInterval: IDLE_REFETCH_MS,
  })
  const shown = shownData(encode)
  // The settings and the summary are the same on every page of the lists. The last
  // answer stays while a page fails to load, and with it what the user typed.
  const [last, setLast] = useState(encode.data)
  if (encode.data && !encode.isPlaceholderData && encode.data !== last) setLast(encode.data)
  // Every route answers with the pages shown, so the answer replaces them.
  const onSuccess = (updated: Encode) => queryClient.setQueryData(key, updated)
  // The user may have turned a page during the save, so its answer gives every page
  // the settings and not the lists.
  function storeSettings(saved: Encode) {
    const patch = (page: Encode | undefined) => page && { ...page, ...settingsOf(saved) }
    queryClient.setQueriesData<Encode>({ queryKey: queryKeys.encodes() }, patch)
    setLast(patch)
    void queryClient.invalidateQueries({ queryKey: queryKeys.encodes() })
  }
  const cancel = useMutation({
    mutationFn: (id: number) => mutations.cancelEncodeJob(id, pages),
    onSuccess,
  })
  const requeue = useMutation({
    mutationFn: (id: number) => mutations.requeueEncodeJob(id, pages),
    onSuccess,
  })
  // A dismissed failure moves to Finished and its video stays unqueued.
  const dismiss = useDismiss()
  const onDismiss = (id: number) => dismiss.mutate([{ kind: "encode_failed", key: String(id) }])
  const busy = cancel.isPending || requeue.isPending || dismiss.isPending
  const errors = [cancel, requeue, dismiss].flatMap((m) => (m.error ? [m.error] : []))

  // The list also holds the failed jobs that wait on the user.
  let waitingTitle = "Waiting"
  if (shown) waitingTitle += ` (${formatCount(shown.summary.open)})`
  if (shown && shown.summary.failed > 0) waitingTitle += `, failed (${formatCount(shown.summary.failed)})`
  waitingTitle += ", oldest first"

  return (
    <Page>
      <div className="overflow-clip rounded-lg border empty:hidden">
        {last ? (
          <>
            <EncodeSettings
              encode={last}
              load={() => api.encode(pages)}
              save={(body) => mutations.replaceEncodeSettings(body, pages)}
              store={storeSettings}
            />
            <SummaryStats summary={last.summary} />
          </>
        ) : (
          <QueryState query={encode}>{() => null}</QueryState>
        )}
      </div>
      {errors.map((e) => (
        <ErrorBox key={e.message} error={e} />
      ))}
      <PageSection title={waitingTitle}>
        <QueryState query={encode}>
          {(data) => (
            <>
              <EncodeJobs
                label="Waiting"
                jobs={data.waiting.items}
                empty={
                  data.enabled
                    ? "No video waits."
                    : "No video waits. Turn on re-encoding to queue stored H.264 and VP9 videos."
                }
                busy={busy}
                onCancel={cancel.mutate}
                onRequeue={requeue.mutate}
                onDismiss={onDismiss}
              />
              <Pagination
                page={waitingPage}
                total={data.waiting.total}
                pageSize={JOB_PAGE}
                onPage={setWaitingPage}
                label="Waiting pages"
              />
            </>
          )}
        </QueryState>
      </PageSection>
      <PageSection title="Finished">
        <QueryState query={encode}>
          {(data) => (
            <>
              <EncodeJobs
                label="Finished"
                jobs={data.finished.items}
                empty="No finished job."
                busy={busy}
                onCancel={cancel.mutate}
                onRequeue={requeue.mutate}
                onDismiss={onDismiss}
              />
              <Pagination
                page={finishedPage}
                total={data.finished.total}
                pageSize={JOB_PAGE}
                onPage={setFinishedPage}
                label="Finished pages"
              />
            </>
          )}
        </QueryState>
      </PageSection>
    </Page>
  )
}
