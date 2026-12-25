import type { ReactNode } from "react"
import { useQuery } from "@tanstack/react-query"
import { BanIcon, PauseIcon, type LucideIcon } from "lucide-react"

import { useIsMobile } from "@/hooks/use-mobile"
import { api } from "@/lib/api"
import { IDLE_REFETCH_MS } from "@/lib/constants"
import { formatClock, formatDateTime } from "@/lib/format"
import { queryKeys } from "@/lib/query-keys"

function future(iso: string | null | undefined): iso is string {
  return !!iso && new Date(iso).getTime() > Date.now()
}

function BlockLine({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon
  title?: string
  children: ReactNode
}) {
  return (
    <p className="flex min-w-0 gap-1.5" title={title}>
      <Icon className="mt-0.5 size-4 shrink-0" />
      <span className="min-w-0 wrap-anywhere">{children}</span>
    </p>
  )
}

// What holds downloads back, on its own line under the header. The pauses YouTube's
// refusals set: one for every archive download, and one per cookie profile, which
// holds back only that profile's downloads. A phone's header has no room for the
// paused badge, so there the user's own pause shows here.
export function DownloadBlocks() {
  const settings = useQuery({
    queryKey: queryKeys.downloadSettings(),
    queryFn: api.downloadSettings,
    refetchInterval: IDLE_REFETCH_MS,
  })
  const profiles = useQuery({
    queryKey: queryKeys.cookieProfiles(),
    queryFn: api.cookieProfiles,
    refetchInterval: IDLE_REFETCH_MS,
  })
  const isMobile = useIsMobile()
  const paused = isMobile && settings.data?.paused
  const blockedUntil = settings.data?.blocked_until
  const blocked = future(blockedUntil)
  const refused = (profiles.data ?? []).filter((p) => future(p.blocked_until))
  if (!paused && !blocked && refused.length === 0) return null
  return (
    <div className="flex flex-col gap-x-6 gap-y-1 border-b bg-destructive/10 px-4 py-2 text-sm text-destructive md:flex-row md:flex-wrap lg:px-6 dark:bg-destructive/20">
      {paused && <BlockLine icon={PauseIcon}>Downloads paused</BlockLine>}
      {blocked && (
        <BlockLine
          icon={BanIcon}
          title={`YouTube refused this client. Archive downloads wait until ${formatDateTime(blockedUntil)}.`}
        >
          YouTube block until {formatClock(blockedUntil)}
        </BlockLine>
      )}
      {refused.map((p) => (
        <BlockLine
          key={p.name}
          icon={BanIcon}
          title={`googlevideo refused downloads with cookie profile ${p.name}. Its downloads wait until ${formatDateTime(p.blocked_until)}, or until its cookie file changes.`}
        >
          {p.name} refused until {formatClock(p.blocked_until)}
        </BlockLine>
      ))}
    </div>
  )
}
