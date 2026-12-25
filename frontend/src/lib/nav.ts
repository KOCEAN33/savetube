import {
  DownloadIcon,
  FilmIcon,
  HouseIcon,
  RadioIcon,
  SettingsIcon,
  ShrinkIcon,
  type LucideIcon,
} from "lucide-react"

export interface NavItem {
  title: string
  url: string
  icon: LucideIcon
}

export const navItems: NavItem[] = [
  { title: "Home", url: "/", icon: HouseIcon },
  { title: "Live", url: "/live", icon: RadioIcon },
  { title: "Videos", url: "/videos", icon: FilmIcon },
  { title: "Downloads", url: "/downloads", icon: DownloadIcon },
  { title: "Encode", url: "/encode", icon: ShrinkIcon },
  { title: "Settings", url: "/settings", icon: SettingsIcon },
]

export const APP_NAME = "savetube"

export const channelHref = (id: string) => `/channels/${encodeURIComponent(id)}`

function idAfter(prefix: string, pathname: string): string | null {
  return pathname.startsWith(prefix) ? decodeURIComponent(pathname.slice(prefix.length)) || null : null
}

// The id a channel page's or a video page's path holds, or null on any other page.
export const channelIdOf = (pathname: string) => idAfter("/channels/", pathname)
export const videoIdOf = (pathname: string) => idAfter("/videos/", pathname)

export function navTitle(pathname: string): string {
  const match = navItems.find((item) =>
    item.url === "/" ? pathname === "/" : pathname.startsWith(item.url)
  )
  return match?.title ?? APP_NAME
}
