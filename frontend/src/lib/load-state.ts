import type { QueryKey, QueryState } from "@tanstack/react-query"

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

// True from the first failure until the first answer. TanStack Query sets a query
// without data back to pending on every new try, so its status alone would show
// the page as loading again.
export function loadFailed(query: { data: unknown; errorUpdateCount: number }): boolean {
  return query.data === undefined && query.errorUpdateCount > 0
}

// The refetch interval of a query that does not poll: only while its load fails.
export function retryFailedMs(query: {
  queryKey: QueryKey
  state: Pick<QueryState, "status" | "error">
}): number | false {
  const { status, error } = query.state
  return status === "error" && !isPermanent(error) && loadLabel(query.queryKey) !== null
    ? IDLE_REFETCH_MS
    : false
}
