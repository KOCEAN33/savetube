const BYTE_UNITS = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"]

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null) return "-"
  let value = bytes
  let unit = 0
  while (Math.abs(value) >= 1024 && unit < BYTE_UNITS.length - 1) {
    value /= 1024
    unit += 1
  }
  const digits = unit === 0 || value >= 100 ? 0 : 1
  return `${value.toFixed(digits)} ${BYTE_UNITS[unit]}`
}

/** A value axis from zero to at least `max` bytes: round steps, all labeled in one unit. */
export function byteAxis(max: number): { ticks: number[]; label: (bytes: number) => string } {
  const unit = max < 1 ? 0 : Math.min(Math.floor(Math.log2(max) / 10), BYTE_UNITS.length - 1)
  const size = 1024 ** unit
  const label = (bytes: number) => `${formatCount(bytes / size)} ${BYTE_UNITS[unit]}`
  if (max <= 0) return { ticks: [0], label }
  const rough = max / size / 4
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 5, 10].map((n) => n * power).find((s) => s >= rough) ?? 10 * power
  const count = Math.ceil(max / size / step)
  return { ticks: Array.from({ length: count + 1 }, (_, i) => i * step * size), label }
}

/** A stream's bitrate: "2.5 Mbps" or "130 kbps". */
export function formatKbps(kbps: number | null | undefined): string {
  if (kbps == null) return "-"
  return kbps >= 1000 ? `${(kbps / 1000).toFixed(1)} Mbps` : `${Math.round(kbps)} kbps`
}

/** Clock form for a single video: 1:02:03 or 4:05. */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return "-"
  const s = Math.round(seconds)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = String(s % 60).padStart(2, "0")
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`
}

/** A duration difference: "+2.5 s" or "-2.0 s". */
export function signedSeconds(diff: number | null): string {
  if (diff == null) return "-"
  return `${diff > 0 ? "+" : ""}${diff.toFixed(1)} s`
}

/** Totals across many videos: "1,234.5 h". */
export function formatHours(seconds: number): string {
  return `${(seconds / 3600).toLocaleString("en-US", { maximumFractionDigits: 1 })} h`
}

export function formatCount(n: number): string {
  return n.toLocaleString("en-US")
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "-"
  return new Date(iso).toLocaleString()
}

/** The one time form the UI shows, local and without seconds: "02:00" today,
 * "10/23 02:00" this year, "2025/10/23 02:00" before. formatDateTime is its tooltip. */
export function formatClock(iso: string | null | undefined): string {
  if (!iso) return "-"
  const d = new Date(iso)
  const now = new Date()
  const pad = (n: number) => String(n).padStart(2, "0")
  const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`
  if (d.toDateString() === now.toDateString()) return time
  const day = `${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${time}`
  return d.getFullYear() === now.getFullYear() ? day : `${d.getFullYear()}/${day}`
}

/** A recording's length in hours and minutes: "4:01" or "0:28". */
export function formatLength(seconds: number): string {
  const m = Math.floor(seconds / 60)
  return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`
}

/** Calendar day `daysAgo` days before today in `timeZone`, as YYYY-MM-DD. */
export function isoDay(timeZone: string, daysAgo = 0): string {
  // The Swedish date format is YYYY-MM-DD, which Date reads as midnight UTC.
  const d = new Date(new Date().toLocaleDateString("sv-SE", { timeZone }))
  d.setUTCDate(d.getUTCDate() - daysAgo)
  return d.toISOString().slice(0, 10)
}

/** yt-dlp upload_date is YYYYMMDD. ISO dates pass through. */
export function formatUploadDate(value: string | null | undefined): string {
  if (!value) return "-"
  return /^\d{8}$/.test(value)
    ? `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}`
    : value
}
