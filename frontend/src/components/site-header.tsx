import { useEffect } from "react"
import { useQuery } from "@tanstack/react-query"
import { useLocation } from "react-router"

import { DownloadPauseToggle } from "@/components/download-pause"
import { Separator } from "@/components/ui/separator"
import { SidebarTrigger } from "@/components/ui/sidebar"
import { api } from "@/lib/api"
import { APP_NAME, channelIdOf, navTitle, videoIdOf } from "@/lib/nav"
import { queryKeys } from "@/lib/query-keys"

function usePageTitle(): string {
  const { pathname } = useLocation()
  const channelId = channelIdOf(pathname)
  const channels = useQuery({ queryKey: queryKeys.channels(), queryFn: api.channels })
  if (channelId === null) return navTitle(pathname)
  return channels.data?.find((c) => c.id === channelId)?.name ?? "Channel"
}

// The browser tab names the video, the channel or the page.
function useDocumentTitle(pageTitle: string) {
  const { pathname } = useLocation()
  const videoId = videoIdOf(pathname)
  const video = useQuery({
    queryKey: queryKeys.video(videoId ?? ""),
    queryFn: () => api.video(videoId ?? ""),
    enabled: videoId !== null,
  })
  const name = (videoId !== null && video.data?.title) || pageTitle
  useEffect(() => {
    document.title = name === APP_NAME ? APP_NAME : `${name} - ${APP_NAME}`
  }, [name])
}

export function SiteHeader() {
  const title = usePageTitle()
  useDocumentTitle(title)

  return (
    <header className="flex h-(--header-height) shrink-0 items-center gap-2 border-b transition-[width,height] ease-linear group-has-data-[collapsible=icon]/sidebar-wrapper:h-(--header-height)">
      <div className="flex w-full min-w-0 items-center gap-1 px-4 lg:gap-2 lg:px-6">
        <SidebarTrigger className="-ml-1" />
        <Separator
          orientation="vertical"
          className="mx-2 data-[orientation=vertical]:h-4"
        />
        <h1 className="min-w-0 truncate text-base font-medium" title={title}>
          {title}
        </h1>
        <div className="ml-auto flex shrink-0 items-center gap-2">
          <DownloadPauseToggle />
        </div>
      </div>
    </header>
  )
}
