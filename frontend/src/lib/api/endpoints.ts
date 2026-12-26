import { get, getPage, request, withQuery } from "@/lib/api/client"
import type {
  AttentionEntry,
  AttentionKind,
  Channel,
  ChannelIn,
  ChannelPatch,
  ChannelPlaylist,
  ChannelScan,
  CookieProfile,
  DailyStat,
  DownloadSettings,
  DownloadSettingsIn,
  Encode,
  EncodePages,
  EncodeSettingsIn,
  FormatWatch,
  Job,
  JobKind,
  JobState,
  Me,
  Pods,
  Source,
  SourceIn,
  SourcePatch,
  Staging,
  StatsSummary,
  Subtitle,
  TitleKept,
  TitlePreview,
  TitleWord,
  TitleWords,
  VideoDetail,
  VideoOrder,
  VideoPage,
} from "@/lib/api/types"

type JobQuery = {
  kind?: JobKind[]
  state?: JobState[]
  channel_id?: string
  video_id?: string
  // Drop a failed or interrupted archive or replace run once a later run of its
  // kind and video succeeded, and a dismissed failure.
  unresolved?: boolean
  limit?: number
  // newest by default. dispatch: running first, then the order the worker takes the queue.
  order?: "newest" | "dispatch"
}

export const mutations = {
  dismissAttention: (items: { kind: AttentionKind; key: string }[]) =>
    request<void>("POST", "/api/attention/dismiss", { items }),
  restoreAttention: (items: { kind: AttentionKind; key: string }[]) =>
    request<void>("POST", "/api/attention/restore", { items }),
  createSources: (body: SourceIn) => request<Source[]>("POST", "/api/sources", body),
  updateSource: (id: number, body: SourcePatch) =>
    request<Source>("PATCH", `/api/sources/${id}`, body),
  pollSource: (id: number) => request<Source>("POST", `/api/sources/${id}/poll`),
  deleteSource: (id: number) => request<void>("DELETE", `/api/sources/${id}`),
  createChannel: (body: ChannelIn) =>
    request<Channel & { sources: Source[] }>("POST", "/api/channels", body),
  updateChannel: (id: string, body: ChannelPatch) =>
    request<Channel>("PATCH", `/api/channels/${encodeURIComponent(id)}`, body),
  replaceDownloadSettings: (body: DownloadSettingsIn) =>
    request<DownloadSettings>("PUT", "/api/download-settings", body),
  // The scheduler moves every staged video on its next check, within a minute.
  moveStaged: () => request<Staging>("POST", "/api/staging/move"),
  setDownloadsPaused: (paused: boolean) =>
    request<DownloadSettings>("PUT", "/api/download-settings/paused", { paused }),
  replaceGlobalWords: (body: TitleWords) => request<TitleWords>("PUT", "/api/words", body),
  replaceEncodeSettings: (body: EncodeSettingsIn, pages: EncodePages) =>
    request<Encode>("PUT", withQuery("/api/encode", pages), body),
  // Queued jobs only: 409 once the encoder claimed the job.
  cancelEncodeJob: (id: number, pages: EncodePages) =>
    request<Encode>("POST", withQuery(`/api/encode/jobs/${id}/cancel`, pages)),
  // A job with Job.retry_now: queues a new archive job for the video, or the same replace.
  retryJob: (id: number) => request<{ job_id: number }>("POST", `/api/jobs/${id}/retry`),
  // Failed jobs only: the video may be queued again.
  requeueEncodeJob: (id: number, pages: EncodePages) =>
    request<Encode>("POST", withQuery(`/api/encode/jobs/${id}/requeue`, pages)),
  // Queues a replace with one video and one audio format at most, ends the
  // automatic replaces, and cancels a queued automatic one. A held video needs
  // `confirm`.
  pickFormat: (videoId: string, body: { format_ids: string[]; confirm: boolean }) =>
    request<FormatWatch>(
      "POST",
      `/api/videos/${encodeURIComponent(videoId)}/formats/pick`,
      body,
    ),
  // Deletes a complete or staged video's files. The row stays as `deleted`, so
  // no poll downloads it again. 409 while a job or an encode holds the video.
  deleteVideo: (videoId: string) =>
    request<void>("DELETE", `/api/videos/${encodeURIComponent(videoId)}`),
  // The scheduler probes the formats now. Up to 120 s while the format watch
  // probes another video first.
  probeFormats: (videoId: string) =>
    request<FormatWatch>("POST", `/api/videos/${encodeURIComponent(videoId)}/formats/probe`),
}

export const api = {
  me: () => get<Me>("/api/me"),
  attention: () => get<AttentionEntry[]>("/api/attention"),
  statsSummary: () => get<StatsSummary>("/api/stats/summary"),
  statsDaily: (days: number) => get<DailyStat[]>("/api/stats/daily", { days }),
  channels: () => get<Channel[]>("/api/channels"),
  sources: () => get<Source[]>("/api/sources"),
  globalWords: () => get<TitleWords>("/api/words"),
  downloadSettings: () => get<DownloadSettings>("/api/download-settings"),
  cookieProfiles: () => get<CookieProfile[]>("/api/cookie-profiles"),
  encode: (pages: EncodePages) => get<Encode>("/api/encode", pages),
  // A POST that writes nothing: it lists live through yt-dlp, which can answer 502 or 504.
  channelPlaylists: (url: string) =>
    request<ChannelPlaylist[]>("POST", "/api/channel-playlists", { url }),
  channelWords: (id: string) => get<TitleWord[]>(`/api/channels/${encodeURIComponent(id)}/words`),
  // A POST that writes nothing: the word lists ride in the body.
  titlePreview: (id: number, body: TitleWords) =>
    request<TitlePreview>("POST", `/api/sources/${id}/title-preview`, body),
  // A POST that writes nothing: it lists the channel live through yt-dlp, which can answer 502 or 504.
  channelScan: (url: string) => request<ChannelScan>("POST", "/api/channel-scan", { url }),
  // A POST that writes nothing: titles that are not stored, such as a scan's.
  titlesPreview: (body: TitleWords & { titles: string[]; channel_id?: string }) =>
    request<TitleKept[]>("POST", "/api/title-preview", body),
  jobs: (query: JobQuery) => get<Job[]>("/api/jobs", query),
  // The same list with the count of every matching job, for numbered pages.
  jobPage: (query: JobQuery & { offset?: number }) => getPage<Job>("/api/jobs", query),
  // Every state is present, zero when no job holds it.
  jobCounts: (query: { kind?: JobKind[]; channel_id?: string }) =>
    get<Record<JobState, number>>("/api/jobs/counts", query),
  pods: () => get<Pods>("/api/pods"),
  staging: () => get<Staging>("/api/staging"),
  videos: (query: {
    // The uploader.
    channel_id?: string
    // Uploaders by name: a group's member channels share it under their own ids.
    channel_name?: string
    // The uploader, or a channel whose sources list the video.
    listed_by?: string
    // Videos the source lists.
    source_id?: number
    type?: string
    state?: string
    q?: string
    // The stored streams. `other` is a known video codec outside the three.
    vcodec?: string
    acodec?: string
    // A bucket of the video's short side: 2160, 1440, 1080, 720, below.
    height?: string
    premium?: boolean
    // By upload date. Default newest.
    order?: VideoOrder
    limit?: number
    offset?: number
  }) => get<VideoPage>("/api/videos", query),
  video: (id: string) => get<VideoDetail>(`/api/videos/${encodeURIComponent(id)}`),
  // A complete video's stored mkv and its Opus audio copy, served with Range.
  mediaUrl: (id: string) => `/api/videos/${encodeURIComponent(id)}/media`,
  audioUrl: (id: string) => `/api/videos/${encodeURIComponent(id)}/audio`,
  // Null for a video without a row: no format watch and no probe yet.
  formatWatch: (id: string) =>
    get<FormatWatch | null>(`/api/videos/${encodeURIComponent(id)}/formats`),
  subtitles: (id: string) => get<Subtitle[]>(`/api/videos/${encodeURIComponent(id)}/subtitles`),
  subtitleUrl: (id: string, lang: string) =>
    `/api/videos/${encodeURIComponent(id)}/subtitles/${encodeURIComponent(lang)}`,
}
