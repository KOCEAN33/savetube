import type { FormatRow, FormatWatch } from "@/lib/api"

export type Kind = FormatRow["kind"]

export const KIND_ORDER: Kind[] = ["video", "audio"]

// "AV1 (399) + Opus (251)": video first, an id the probe no longer lists as is.
export function formatList(ids: string[], formats: FormatRow[]): string {
  return ids
    .map(
      (id) =>
        formats.find((r) => r.format_id === id) ?? { format_id: id, codec: id, kind: "video" as Kind },
    )
    .sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind))
    .map((r) => (r.codec === r.format_id ? r.format_id : `${r.codec} (${r.format_id})`))
    .join(" + ")
}

export const offeredUpgrades = (w: FormatWatch) => w.formats.filter((r) => r.recommended && !r.is_stored)

// The better formats the last probe found, unless a replace is already on its way.
export function upgradeOf(w: FormatWatch): { title: string; formats: string } | null {
  const upgrades = offeredUpgrades(w)
  if (!upgrades.length || w.replace?.state === "queued" || w.replace?.state === "running")
    return null
  const kinds = KIND_ORDER.filter((k) => upgrades.some((r) => r.kind === k))
  return {
    title: `Better ${kinds.join(" and ")} available`,
    formats: formatList(upgrades.map((r) => r.format_id), w.formats),
  }
}
