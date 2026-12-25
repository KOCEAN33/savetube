import type { ReactNode } from "react"
import { keepPreviousData, useQuery } from "@tanstack/react-query"

import { RunningJob } from "@/components/job-row"
import { JobList } from "@/components/jobs-table"
import { Pagination } from "@/components/pagination"
import { QueryState } from "@/components/query-state"
import { usePageParam } from "@/hooks/use-page-param"
import { api } from "@/lib/api"
import { DOWNLOAD_KINDS, FINISHED_JOB_STATES, JOB_PAGE } from "@/lib/constants"
import { formatCount } from "@/lib/format"
import { loadFailed, shownData } from "@/lib/load-state"
import { queryKeys } from "@/lib/query-keys"
import { refetchMs } from "@/lib/refetch"

// One of the lists under its sub-heading. Without its data both go.
function JobGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="not-first:border-t has-[>[data-slot=group-body]:empty]:hidden">
      <h3 className="border-b bg-muted px-3 py-2 text-sm font-medium">{title}</h3>
      <div data-slot="group-body">{children}</div>
    </section>
  )
}

// The running download first, then the queued jobs in the order the
// worker takes them, then the latest finished jobs.
export function ChannelJobs({ channelId }: { channelId: string }) {
  const [queuedPage, setQueuedPage] = usePageParam("qpage")
  const [recentPage, setRecentPage] = usePageParam("fpage")
  const running = useQuery({
    queryKey: queryKeys.runningJobs(channelId),
    queryFn: () => api.jobs({ kind: DOWNLOAD_KINDS, channel_id: channelId, state: ["running"] }),
    refetchInterval: (q) => refetchMs(Boolean(q.state.data?.length)),
  })
  const busy = (running.data?.length ?? 0) > 0
  const queued = useQuery({
    queryKey: queryKeys.queuedJobs(channelId, queuedPage),
    queryFn: () =>
      api.jobPage({
        kind: DOWNLOAD_KINDS,
        channel_id: channelId,
        state: ["queued"],
        order: "dispatch",
        limit: JOB_PAGE,
        offset: (queuedPage - 1) * JOB_PAGE,
      }),
    placeholderData: keepPreviousData,
    refetchInterval: refetchMs(busy),
  })
  const recent = useQuery({
    queryKey: queryKeys.channelRecentJobs(channelId, recentPage),
    queryFn: () =>
      api.jobPage({
        kind: DOWNLOAD_KINDS,
        channel_id: channelId,
        state: FINISHED_JOB_STATES,
        limit: JOB_PAGE,
        offset: (recentPage - 1) * JOB_PAGE,
      }),
    placeholderData: keepPreviousData,
    refetchInterval: refetchMs(busy),
  })
  const queuedShown = shownData(queued)
  // Nothing at all lets the page's section hide its own heading too.
  if ([running, queued, recent].every(loadFailed)) return null

  return (
    <>
      <JobGroup title="Downloading now">
        <QueryState query={running}>
          {(jobs) =>
            jobs.length === 0 ? (
              <p className="p-3 text-sm text-muted-foreground">Nothing is downloading.</p>
            ) : (
              <ul className="flex flex-col divide-y">
                {jobs.map((j) => (
                  <RunningJob key={j.id} job={j} />
                ))}
              </ul>
            )
          }
        </QueryState>
      </JobGroup>
      <JobGroup title={`Queued${queuedShown ? ` (${formatCount(queuedShown.total)})` : ""}, next first`}>
        <QueryState query={queued}>
          {(page) => (
            <>
              {page.total === 0 ? (
                <p className="p-3 text-sm text-muted-foreground">Nothing waits.</p>
              ) : (
                <JobList label="Queued" jobs={page.items} />
              )}
              <Pagination
                page={queuedPage}
                total={page.total}
                pageSize={JOB_PAGE}
                onPage={setQueuedPage}
                label="Queued pages"
              />
            </>
          )}
        </QueryState>
      </JobGroup>
      <JobGroup title="Recently finished">
        <QueryState query={recent}>
          {(page) => (
            <>
              <JobList label="Finished" jobs={page.items} empty="No finished job yet." />
              <Pagination
                page={recentPage}
                total={page.total}
                pageSize={JOB_PAGE}
                onPage={setRecentPage}
                label="Finished pages"
              />
            </>
          )}
        </QueryState>
      </JobGroup>
    </>
  )
}
