// The API's names for the generated schema types. A change to a type belongs in the
// backend's Pydantic model, then `make api-types` regenerates the schema.
import type { components, paths } from "@/lib/api/schema"

type Schemas = components["schemas"]
type GetQuery<P extends keyof paths> = paths[P] extends { get: { parameters: { query?: infer Q } } }
  ? NonNullable<Q>
  : never

export type VideoType = Schemas["VideoType"]
export type JobKind = Schemas["JobKind"]
export type JobState = Schemas["JobState"]
export type MissReason = Schemas["MissReason"]

export type Me = Schemas["User"]
export type StatsSummary = Schemas["Summary"]
export type DailyStat = Schemas["DailyStat"]

export type Channel = Schemas["ChannelOut"]
export type Membership = Schemas["MembershipOut"]
export type CookieProfile = Schemas["CookieProfileOut"]
export type Source = Schemas["SourceOut"]

export type Job = Schemas["JobOut"]
export type JobStep = Extract<NonNullable<Job["progress"]>, { step: unknown }>
export type Pods = Schemas["PodsOut"]
export type RecorderJob = Schemas["RecorderOut"]
export type Staging = Schemas["StagedOut"]

export type Video = Schemas["VideoOut"]
export type VideoDetail = Schemas["VideoDetail"]
export type VideoState = Schemas["VideoState"]
export type VideoOrder = NonNullable<GetQuery<"/api/videos">["order"]>
export type VideoPage = Schemas["VideoPage"]
export type FormatRow = Schemas["FormatRow"]
export type FormatWatch = Schemas["FormatWatchOut"]
export type Subtitle = Schemas["SubtitleOut"]

export type AttentionEntry = Schemas["AttentionOut"]
export type AttentionCause = AttentionEntry["cause"]
export type AttentionKind = Schemas["DismissItem"]["kind"]

export type Tab = Schemas["Tab"]
export type VideoTab = Exclude<Tab, "playlists">
export type SourceIn = Schemas["SourceIn"]
export type SourcePatch = Schemas["SourcePatch"]

export type ChannelPlaylist = Schemas["ChannelPlaylist"]
export type TitleWord = Schemas["WordCount"]
export type TitleWords = Schemas["WordsIn-Output"]
export type TitlePreview = Schemas["Preview"]
export type TitleKept = Schemas["TitleKept"]
export type ChannelScan = Schemas["ChannelScan"]
export type ChannelSettings = Pick<Channel, "date_after" | "format" | "watch_lives">
export type ChannelIn = Schemas["ChannelIn"]
export type ChannelPatch = Schemas["ChannelPatch"]

export type DownloadSettingsIn = Schemas["DownloadSettingsIn"]
export type DownloadSettings = Schemas["DownloadSettingsOut"]

export type EncodeState = Schemas["EncodeState"]
export type EncodeJob = Schemas["EncodeJobOut"]
export type EncodeSettingsIn = Schemas["EncodeSettingsIn"]
export type EncodeTune = EncodeSettingsIn["tune"]
export type EncodePages = GetQuery<"/api/encode">
export type EncodeSummary = Schemas["EncodeSummary"]
export type Encode = Schemas["EncodeOut"]
