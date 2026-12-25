import type { Job } from "@/lib/api"
import { formatClock } from "@/lib/format"

// Why the backend has no next event for a job that ended without its video: the
// cases `next_events` leaves out.
function settledText({ kind, video_state }: Pick<Job, "kind" | "video_state">): string {
  if (video_state === null) return "Nothing retries it by itself."
  if (video_state === "deleted") return "The video was deleted, so no retry runs."
  const stored = video_state === "complete" || video_state === "staged"
  // A replace starts from a stored video, so that says nothing about its failure.
  if (kind === "replace" && video_state !== "complete")
    return "The archive does not hold the video, so nothing is replaced."
  if (kind !== "replace" && stored) return "The video is stored."
  return "Another job took over."
}

// What happens next to a failed, missed or interrupted job, as the backend decided
// it. Null for a job in another state, and for one without `next` when the caller
// leaves out its state.
export function nextText(
  job: Pick<Job, "kind" | "next" | "video_state"> & Partial<Pick<Job, "state">>,
): string | null {
  if (!job.next) {
    const ended =
      job.state === "failed" || job.state === "missed" || job.state === "interrupted"
    return ended ? settledText(job) : null
  }
  const { event, at } = job.next
  // A live is over by then: a poll downloads the video YouTube keeps of it.
  if (job.kind === "record" && event === "next_poll")
    return "The next poll downloads the video instead."
  if (job.kind === "record" && event === "later")
    return at
      ? `A poll after ${formatClock(at)} downloads the video instead.`
      : "A poll downloads the video once the live is over."
  switch (event) {
    case "resumes":
      return "Resumes by itself."
    case "next_poll":
      return job.kind === "replace"
        ? "Tries again at the next format check."
        : "Tries again at the next poll."
    case "later":
      return at ? `Next automatic try ${formatClock(at)}.` : "Tries again after the live ends."
    case "needs_member":
      return "Add a member cookie profile. A retry fails until then."
    case "none":
      return job.video_state === "gone"
        ? "Gone from YouTube, so no retry runs."
        : "Nothing retries it by itself."
  }
}
