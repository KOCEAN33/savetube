import type { FetchStatus, QueryKey, QueryState } from "@tanstack/react-query"

import { ApiError } from "@/lib/api"
import { IDLE_REFETCH_MS } from "@/lib/constants"
import type { queryKeys } from "@/lib/query-keys"

type KeyRoot = ReturnType<(typeof queryKeys)[keyof typeof queryKeys]>[0]

// What the load notice calls the data under each key's first element. Null for
// a query only a dialog runs: the dialog shows that failure itself.
const LOAD_LABEL: Record<KeyRoot, string | null> = {
  me: "your account",
  channels: "channels",
  sources: "sources",
  words: "title words",
  "download-settings": "download settings",
  "cookie-profiles": "cookie profiles",
  encode: "encode jobs",
  staging: "staged videos",
  stats: "statistics",
  "channel-words": "suggested words",
  "channel-playlists": null,
  "title-preview": "title preview",
  "titles-preview": null,
  video: "the video",
  attention: "the Needs attention list",
  videos: "videos",
  jobs: "jobs",
  pods: "recorders",
}

export function loadLabel(key: QueryKey): string | null {
  // A video's parts, such as its subtitles, are named by the key's last element.
  if (key[0] === "video" && key.length > 2) return String(key[2])
  return LOAD_LABEL[key[0] as KeyRoot]
}

// A 4xx answers the same on every try.
export function isPermanent(error: unknown): boolean {
  return error instanceof ApiError && error.status < 500
}

interface LoadResult<T> {
  data: T | undefined
  errorUpdateCount: number
  fetchStatus: FetchStatus
  isPlaceholderData?: boolean
}

// True from the first failure until the first answer, and while an offline browser
// holds the request back. TanStack Query sets a query without data back to pending
// on every new try, so its status alone would show the page as loading again, or
// show the previous page's rows, which stand in as placeholder data.
export function loadFailed(query: LoadResult<unknown>): boolean {
  if (query.data !== undefined && !query.isPlaceholderData) return false
  return query.errorUpdateCount > 0 || query.fetchStatus === "paused"
}

// The data a page may show, for a count outside QueryState.
export function shownData<T>(query: LoadResult<T>): T | undefined {
  return loadFailed(query) ? undefined : query.data
}

// The refetch interval of a query that does not poll: only while its load fails.
export function retryFailedMs(query: {
  state: Pick<QueryState, "status" | "error">
}): number | false {
  const { status, error } = query.state
  return status === "error" && !isPermanent(error) ? IDLE_REFETCH_MS : false
}
