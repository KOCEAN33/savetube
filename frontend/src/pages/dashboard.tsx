import { useQuery } from "@tanstack/react-query"
import { lazy, Suspense, type ReactNode } from "react"

import { AttentionCard } from "@/components/attention-card"
import { DataTable } from "@/components/data-table"
import { DownloadsCard } from "@/components/downloads-card"
import { RecordingCard } from "@/components/recorders"
import { SectionCards } from "@/components/section-cards"
import { SourcesWaitingCard } from "@/components/sources-waiting-card"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { loadFailed } from "@/lib/load-state"
import { queryKeys } from "@/lib/query-keys"

// recharts is large, so the chart is its own chunk and the cards render first.
const AddedPerDayChart = lazy(() =>
  import("@/components/added-per-day-chart").then((m) => ({ default: m.AddedPerDayChart })),
)

// Keep the box model in sync with AddedPerDayChart so the layout does not
// jump: title line 22px, description line 20px, chart 250px.
function ChartSkeleton() {
  return (
    <Card>
      <CardHeader>
        <Skeleton className="h-[22px] w-40" />
        <Skeleton className="h-5 w-32" />
      </CardHeader>
      <CardContent className="px-2 pt-4 sm:px-6 sm:pt-6">
        <Skeleton className="h-[250px] w-full" />
      </CardContent>
    </Card>
  )
}

// Downloads sits between the chart and the storage table, and still shows
// while the statistics load or fail.
function Statistics({ downloads }: { downloads: ReactNode }) {
  const summary = useQuery({ queryKey: queryKeys.statsSummary(), queryFn: api.statsSummary })
  const daily = useQuery({ queryKey: queryKeys.statsDaily(90), queryFn: () => api.statsDaily(90) })
  // The API counts a day in this zone, not the browser's.
  const settings = useQuery({ queryKey: queryKeys.downloadSettings(), queryFn: api.downloadSettings })

  if (!summary.data || !daily.data || !settings.data) {
    if (loadFailed(summary) || loadFailed(daily) || loadFailed(settings)) return downloads
    return (
      <>
        <div className="flex flex-col gap-6 px-4 lg:px-6">
          <Skeleton className="h-40 w-full" />
          <ChartSkeleton />
        </div>
        {downloads}
      </>
    )
  }

  const { timezone } = settings.data
  return (
    <>
      <SectionCards summary={summary.data} daily={daily.data} timezone={timezone} />
      <div className="px-4 lg:px-6">
        <Suspense fallback={<ChartSkeleton />}>
          <AddedPerDayChart daily={daily.data} timezone={timezone} />
        </Suspense>
      </div>
      {downloads}
      <DataTable summary={summary.data} />
    </>
  )
}

export function DashboardPage() {
  return (
    <div className="flex flex-col gap-4 py-4 md:gap-6 md:py-6">
      {/* Empty while no source waits, so its gap goes too. */}
      <div className="px-4 empty:hidden lg:px-6">
        <SourcesWaitingCard />
      </div>
      {/* Empty while nothing needs attention, so its gap goes too. */}
      <div className="px-4 empty:hidden lg:px-6">
        <AttentionCard />
      </div>
      {/* Empty while nothing records, so its gap goes too. */}
      <div className="px-4 empty:hidden lg:px-6">
        <RecordingCard />
      </div>
      <Statistics
        downloads={
          <div className="px-4 lg:px-6">
            <DownloadsCard />
          </div>
        }
      />
    </div>
  )
}
