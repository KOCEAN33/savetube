import type { Video } from "@/lib/api"
import { formatKbps } from "@/lib/format"

const joined = (parts: (string | null | false)[], separator: string) =>
  parts.filter(Boolean).join(separator)

/** The short side and frame rate, "1080p60", so a vertical short reads 1080p. */
function resolution(v: Video): string | null {
  const side = Math.min(v.video_width ?? Infinity, v.video_height ?? Infinity)
  if (side === Infinity) return null
  return `${side}p${v.video_fps ? Math.round(v.video_fps) : ""}`
}

/** The stored video stream, "1080p60 AV1". Empty when nothing is stored. */
export function videoQuality(v: Video): string {
  return joined([resolution(v), v.video_codec], " ")
}

/** Both stored streams, "1080p60 AV1 + Opus". */
export function streamQuality(v: Video): string {
  return joined([videoQuality(v), v.audio_codec], " + ")
}

/** Everything known of the stored streams: "1080p60 AV1 + Opus, 2.5 Mbps, format 399+251". */
export function fullQuality(v: Video): string {
  return joined(
    [
      streamQuality(v),
      v.video_kbps !== null && formatKbps(v.video_kbps),
      v.format_id && `format ${v.format_id}`,
      v.premium && "Premium",
      v.origin,
    ],
    ", ",
  )
}
