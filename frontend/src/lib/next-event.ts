import type { Job } from "@/lib/api"
import { formatClock } from "@/lib/format"

// What happens next to a failed, missed or interrupted job, as the backend decided
// it. Null where nothing is left to say: another state, or a later job took it over.
export function nextText(job: Pick<Job, "kind" | "next" | "video_state">): string | null {
  if (!job.next) return null
  const { event, at } = job.next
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
