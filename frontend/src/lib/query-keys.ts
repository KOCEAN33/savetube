import type { JobState, TitleWords, VideoOrder, VideoState, VideoType } from "@/lib/api"

// Every query key in the app. A key that starts with another key's elements
// is invalidated with it, so a key's leading elements must not change.
export const queryKeys = {
  me: () => ["me"] as const,
  channels: () => ["channels"] as const,
  sources: () => ["sources"] as const,
  words: () => ["words"] as const,
  downloadSettings: () => ["download-settings"] as const,
  cookieProfiles: () => ["cookie-profiles"] as const,
  // The prefix of every page of the Encode page.
  encodes: () => ["encode"] as const,
  encode: (waitingPage: number, finishedPage: number) =>
    [...queryKeys.encodes(), waitingPage, finishedPage] as const,
  staging: () => ["staging"] as const,
  statsSummary: () => ["stats", "summary"] as const,
  statsDaily: (days: number) => ["stats", "daily", days] as const,
  channelWords: (channelId: string | null) => ["channel-words", channelId] as const,
  channelPlaylists: (base: string) => ["channel-playlists", base] as const,
  // The prefix of every stored source's title preview.
  titlePreviews: () => ["title-preview"] as const,
  titlePreview: (sourceId: number, body: TitleWords) =>
    [...queryKeys.titlePreviews(), sourceId, body] as const,
  titlesPreview: (channelId: string | undefined, titles: string[], body: TitleWords) =>
    ["titles-preview", channelId, titles, body] as const,
  video: (id: string) => ["video", id] as const,
  subtitles: (videoId: string) => ["video", videoId, "subtitles"] as const,
  formatWatch: (videoId: string) => ["video", videoId, "formats"] as const,
  attention: () => ["attention"] as const,
  videos: (filter: {
    q: string
    type: VideoType | undefined
    state: VideoState | undefined
    channelId: string | undefined
    channelNameParam: string | undefined
    listedBy: string | undefined
    vcodec: string | undefined
    acodec: string | undefined
    height: string | undefined
    premium: string | undefined
    order: VideoOrder
    page: number
  }) => ["videos", filter] as const,
  typeTotal: (filter: { listedBy: string; type: VideoType; state: "complete"; limit: 1 }) =>
    ["videos", filter] as const,
  videoPage: (
    filter: ({ source_id: number } | { listed_by: string; type: VideoType }) & {
      q: string
      order: VideoOrder
      page: number
    }
  ) => ["videos", "page", filter] as const,
  // The prefix of every job list and count.
  jobs: () => ["jobs"] as const,
  // `scope` is a channel id, or "all" for every channel.
  downloadJobCounts: (scope: string) => ["jobs", "downloads", scope, "counts"] as const,
  runningJobs: (scope = "all") => ["jobs", "archive", scope, "running"] as const,
  queuedJobs: (scope: string, page: number) => ["jobs", "archive", scope, "queued", page] as const,
  channelRecentJobs: (channelId: string, page: number) =>
    ["jobs", "archive", channelId, "recent", page] as const,
  allRecentJobs: (filter: { state: JobState | undefined; unresolved: boolean; page: number }) =>
    ["jobs", "archive", "all", "recent", filter] as const,
  // The newest failed run of one video.
  videoFailure: (videoId: string) => ["jobs", "video", videoId, "failure"] as const,
  recordJobs: (state: JobState | undefined) => ["jobs", "record", state] as const,
  recordingNow: () => ["jobs", "record", "now"] as const,
  scheduledRecords: () => ["jobs", "record", "scheduled"] as const,
  pods: () => ["pods"] as const,
}
