import { useQuery } from "@tanstack/react-query"

import { api } from "@/lib/api"
import { channelIdOf, navTitle } from "@/lib/nav"
import { queryKeys } from "@/lib/query-keys"

// What the UI calls the page at `pathname`: the channel's name, else the sidebar's title.
export function usePageTitle(pathname: string): string {
  const channelId = channelIdOf(pathname)
  const channels = useQuery({ queryKey: queryKeys.channels(), queryFn: api.channels })
  if (channelId === null) return navTitle(pathname)
  return channels.data?.find((c) => c.id === channelId)?.name ?? "Channel"
}
