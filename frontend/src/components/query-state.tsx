import type { ReactNode } from "react"
import type { UseQueryResult } from "@tanstack/react-query"
import { cn } from "cn"

import { Skeleton } from "@/components/ui/skeleton"
import { loadFailed } from "@/lib/load-state"

// A failed load renders nothing here: the layout's LoadNotice names it once per
// page. Data on screen stays through a failed refetch.
export function QueryState<T>({
  query,
  children,
  className = "h-32",
}: {
  query: UseQueryResult<T>
  children: (data: T) => ReactNode
  // The size of the loading placeholder.
  className?: string
}) {
  if (loadFailed(query)) return null
  if (query.data === undefined) return <Skeleton className={cn("w-full", className)} />
  return <>{children(query.data)}</>
}

// The error of something the user did, next to it.
export function ErrorBox({ error }: { error: Error }) {
  return (
    <div className="rounded-lg border border-destructive/50 p-4 text-sm text-destructive">
      {error.message}
    </div>
  )
}

export function Page({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col gap-6 px-4 py-4 md:py-6 lg:px-6">
      {children}
    </div>
  )
}

export function PageSection({
  title,
  actions,
  children,
}: {
  title: string
  actions?: ReactNode
  children: ReactNode
}) {
  // Without its data the section goes, unless its actions could be what failed the load.
  return (
    <section
      className={cn(
        "flex flex-col gap-3",
        !actions && "has-[>[data-slot=section-body]:empty]:hidden",
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{title}</h2>
        {actions}
      </div>
      <div data-slot="section-body" className="overflow-clip rounded-lg border empty:hidden">
        {children}
      </div>
    </section>
  )
}
