import { useEffect, useState, type CSSProperties } from "react"
import { Link, Outlet, useLocation, useRouteError, useSearchParams } from "react-router"

import { AppSidebar } from "@/components/app-sidebar"
import { DismissUndo } from "@/components/dismiss-undo"
import { DownloadBlocks } from "@/components/download-blocks"
import { LeaveGuard } from "@/components/leave-guard"
import { LoadNotice } from "@/components/load-notice"
import { LoginCover, LoginWall } from "@/components/login-wall"
import { SiteHeader } from "@/components/site-header"
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"
import { useCameFrom } from "@/hooks/use-came-from"
import { useMe } from "@/hooks/use-me"
import { AUTH_ERROR_PARAM } from "@/lib/api"
import { loadFailed } from "@/lib/load-state"
import { getSidebarOpen, setSidebarOpen } from "@/lib/sidebar"

export function AppLayout() {
  const me = useMe()
  const cameFrom = useCameFrom()
  const { pathname } = useLocation()
  const [search, setSearch] = useSearchParams()
  const [sidebarOpen, setOpen] = useState(getSidebarOpen)
  const signedIn = Boolean(me.data)

  // A repeated callback after a successful login lands here signed in, with an
  // error the user need not see.
  useEffect(() => {
    if (signedIn && search.has(AUTH_ERROR_PARAM)) {
      search.delete(AUTH_ERROR_PARAM)
      setSearch(search, { replace: true })
    }
  }, [signedIn, search, setSearch])

  const signedOut = me.data === null
  const [opened, setOpened] = useState(false)
  if (signedOut && !opened) return <LoginWall />
  // The pages would only show their own "Not signed in" errors meanwhile.
  if (me.data === undefined && !loadFailed(me)) return null
  if (!opened) setOpened(true)

  return (
    <SidebarProvider
      inert={signedOut}
      open={sidebarOpen}
      onOpenChange={(open) => {
        setSidebarOpen(open)
        setOpen(open)
      }}
      style={
        {
          "--sidebar-width": "calc(var(--spacing) * 72)",
          "--header-height": "calc(var(--spacing) * 12)",
        } as CSSProperties
      }
    >
      {signedOut && <LoginCover />}
      <AppSidebar variant="inset" />
      {/* min-w-0 keeps wide content from widening the page: it truncates, wraps or
          scrolls inside its own box. */}
      <SidebarInset className="min-w-0">
        <SiteHeader />
        <DownloadBlocks />
        <LoadNotice />
        <div className="@container/main flex flex-1 flex-col">
          <LeaveGuard signedOut={signedOut}>
            <Outlet context={cameFrom} />
          </LeaveGuard>
        </div>
        <DismissUndo key={pathname} />
      </SidebarInset>
    </SidebarProvider>
  )
}

export function NotFound() {
  return <p className="p-6 text-sm text-muted-foreground">Page not found.</p>
}

// A page that throws while rendering shows this inside the layout, so the
// sidebar stays usable.
export function RouteError() {
  const error = useRouteError()
  const message = error instanceof Error ? error.message : String(error)
  return (
    <div className="flex flex-col gap-2 p-6">
      <p className="text-sm font-medium">This page failed to load.</p>
      <p className="font-mono text-xs text-muted-foreground">{message}</p>
      <Link to="/" className="text-sm text-muted-foreground hover:underline">
        Back to Home
      </Link>
    </div>
  )
}
