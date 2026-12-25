import { useState } from "react"
import { flushSync } from "react-dom"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Trash2Icon } from "lucide-react"
import { Link, useNavigate, useOutletContext, useParams } from "react-router"

import { Clock } from "@/components/clock"
import { FormatWatchCard } from "@/components/format-watch"
import { ErrorBox, Page, QueryState } from "@/components/query-state"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardTitle } from "@/components/ui/card"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { UnplayableNote, VideoPlayer } from "@/components/video-player"
import { ChannelYouTubeLink, VideoYouTubeLink } from "@/components/youtube-link"
import { useFormatWatch } from "@/hooks/use-format-watch"
import { usePageTitle } from "@/hooks/use-page-title"
import { api, mutations, type VideoDetail } from "@/lib/api"
import { IDLE_REFETCH_MS } from "@/lib/constants"
import { formatBytes, formatCount, formatDuration, formatUploadDate } from "@/lib/format"
import { upgradeOf } from "@/lib/format-watch"
import { retryFailedMs } from "@/lib/load-state"
import { getPlayerWide, setPlayerWide } from "@/lib/player-width"
import { streamQuality } from "@/lib/quality"
import { queryKeys } from "@/lib/query-keys"
import { cn } from "@/lib/utils"

function infoString(info: VideoDetail["info"], key: string): string | null {
  const value = info?.[key]
  if (typeof value === "string") return value
  if (typeof value === "number") return formatCount(value)
  return null
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm">{children}</dd>
    </div>
  )
}

// Deletes the stored files after a confirm. The scheduler refuses (409) while a
// job or an encode holds the video, and the dialog shows its reason.
function DeleteVideoButton({ video }: { video: VideoDetail }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [confirming, setConfirming] = useState(false)
  const remove = useMutation({
    mutationFn: () => mutations.deleteVideo(video.id),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: queryKeys.video(video.id) })
      void queryClient.invalidateQueries({ queryKey: ["videos"] })
      void queryClient.invalidateQueries({ queryKey: ["stats"] })
      void queryClient.invalidateQueries({ queryKey: queryKeys.channels() })
      // Back to the list the user came from, else the Videos page.
      if ((window.history.state as { idx?: number } | null)?.idx) void navigate(-1)
      else void navigate("/videos", { replace: true })
    },
  })

  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setConfirming(true)}>
        <Trash2Icon />
        Delete
      </Button>
      <Dialog
        open={confirming}
        onOpenChange={(open) => {
          setConfirming(open)
          if (!open) remove.reset()
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete this video?</DialogTitle>
            <DialogDescription>
              &ldquo;{video.title}&rdquo; and its files, {formatBytes(video.size_bytes)}, are
              deleted from the archive. This cannot be undone. No poll downloads it again.
            </DialogDescription>
          </DialogHeader>
          {remove.isError && <ErrorBox error={remove.error} />}
          <DialogFooter>
            <DialogClose asChild>
              <Button variant="outline">Cancel</Button>
            </DialogClose>
            <Button
              variant="destructive"
              disabled={remove.isPending}
              onClick={() => remove.mutate()}
            >
              Delete video
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

// Leads to the list the video was opened from, with its filters and page.
function BackLink() {
  const to = useOutletContext<string | null>() ?? "/videos"
  const title = usePageTitle(to.split("?")[0])
  return (
    <Link to={to} className="w-fit max-w-full truncate text-sm text-muted-foreground hover:underline">
      Back to {title}
    </Link>
  )
}

// What a user checks first, beside a narrow player and under a wide one.
function Overview({ video: v, onChooseFormat }: { video: VideoDetail; onChooseFormat: () => void }) {
  const channels = useQuery({ queryKey: queryKeys.channels(), queryFn: api.channels })
  const channel =
    infoString(v.info, "channel") ?? channels.data?.find((c) => c.id === v.channel_id)?.name
  const complete = v.state === "complete"
  const watch = useFormatWatch(v.id, complete)
  const upgrade = watch.data && upgradeOf(watch.data)
  const stored = [streamQuality(v), v.size_bytes !== null && formatBytes(v.size_bytes)]
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div className="flex flex-col gap-1">
        <CardTitle className="text-xl wrap-anywhere">{v.title}</CardTitle>
        <p className="flex flex-wrap items-center gap-x-1.5 text-muted-foreground">
          <span className="wrap-anywhere">{channel ?? v.channel_id}</span>
          <ChannelYouTubeLink id={v.channel_id} name={channel} />
          <span>{formatUploadDate(v.upload_date)}</span>
        </p>
        <VideoYouTubeLink id={v.id} title={v.title} className="w-fit" />
      </div>
      {complete && (
        <div>
          <p>
            {v.verified_at ? (
              <>
                Verified <Clock iso={v.verified_at} />
              </>
            ) : (
              "Not verified"
            )}
          </p>
          <p>{stored.filter(Boolean).join(", ")}</p>
        </div>
      )}
      {upgrade && (
        <div>
          <p className="font-medium">{upgrade.title}</p>
          <p className="text-muted-foreground wrap-anywhere">{upgrade.formats}</p>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2 empty:hidden">
        {upgrade && (
          <Button size="sm" variant="outline" onClick={onChooseFormat}>
            Choose format
          </Button>
        )}
        {(complete || v.state === "staged") && <DeleteVideoButton video={v} />}
      </div>
    </div>
  )
}

export function VideoDetailPage() {
  const { id = "" } = useParams()
  const [wide, setWide] = useState(getPlayerWide)
  const [formatsOpen, setFormatsOpen] = useState(false)
  // A staged video turns complete when the move lands, and the player replaces the note.
  const video = useQuery({
    queryKey: queryKeys.video(id),
    queryFn: () => api.video(id),
    refetchInterval: (q) => (q.state.data?.state === "staged" ? IDLE_REFETCH_MS : retryFailedMs(q)),
  })

  function changeWidth(next: boolean) {
    setPlayerWide(next)
    setWide(next)
  }

  function chooseFormat() {
    // The card has to have its open height before the page can scroll to it.
    flushSync(() => setFormatsOpen(true))
    const card = document.getElementById("format-watch")
    card?.scrollIntoView({ block: "start" })
    card?.querySelector("button")?.focus({ preventScroll: true })
  }

  return (
    <Page>
      <BackLink />
      <QueryState query={video}>
        {(v) => {
          const description = infoString(v.info, "description")
          return (
            <Card>
              {/* Only the class changes with the width: another element tree would
                  remount the player and stop it. */}
              <CardContent
                className={cn("grid grid-cols-1 gap-6", !wide && "@4xl/main:grid-cols-[minmax(0,1fr)_18rem]")}
              >
                {v.state === "complete" ? (
                  <VideoPlayer video={v} wide={wide} onWide={changeWidth} />
                ) : (
                  <UnplayableNote id={v.id} state={v.state} />
                )}
                <Overview video={v} onChooseFormat={chooseFormat} />
              </CardContent>
              <CardContent className="flex flex-col gap-6">
                <dl className="grid grid-cols-2 gap-4 md:grid-cols-4">
                  <Field label="ID">
                    <span className="font-mono">{v.id}</span>
                  </Field>
                  <Field label="Type">{v.type}</Field>
                  <Field label="State">
                    <Badge variant="outline">{v.state}</Badge>
                  </Field>
                  <Field label="Duration">{formatDuration(v.duration)}</Field>
                  <Field label="Completed">
                    <Clock iso={v.completed_at} />
                  </Field>
                  <Field label="Checks">
                    {v.verified_at ? v.verified_checks?.join(", ") || "no check ran" : "-"}
                  </Field>
                  <Field label="Views">{infoString(v.info, "view_count") ?? "-"}</Field>
                  <Field label="Resolution">{infoString(v.info, "resolution") ?? "-"}</Field>
                  <Field label="Format">{infoString(v.info, "format") ?? "-"}</Field>
                </dl>
                {description && (
                  <p className="max-h-48 overflow-auto text-sm whitespace-pre-wrap text-muted-foreground">
                    {description}
                  </p>
                )}
                {v.info && (
                  <details className="rounded-lg border">
                    <summary className="cursor-pointer p-3 text-sm font-medium">
                      Raw yt-dlp info
                    </summary>
                    <pre className="max-h-[32rem] overflow-auto border-t p-3 text-xs">
                      {JSON.stringify(v.info, null, 2)}
                    </pre>
                  </details>
                )}
              </CardContent>
            </Card>
          )
        }}
      </QueryState>
      {video.data?.state === "complete" && (
        <FormatWatchCard videoId={id} open={formatsOpen} onOpen={setFormatsOpen} />
      )}
    </Page>
  )
}
