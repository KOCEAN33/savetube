import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { ChevronDownIcon } from "lucide-react"
import { useSearchParams } from "react-router"

import { RunningJob } from "@/components/job-row"
import { JobList } from "@/components/jobs-table"
import { Pagination } from "@/components/pagination"
import { Page, PageSection, QueryState } from "@/components/query-state"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { usePageParam } from "@/hooks/use-page-param"
import { api, type JobState } from "@/lib/api"
import { DOWNLOAD_KINDS, FINISHED_JOB_STATES, JOB_PAGE } from "@/lib/constants"
import { formatCount } from "@/lib/format"
import { shownData } from "@/lib/load-state"
import { queryKeys } from "@/lib/query-keys"
import { refetchMs } from "@/lib/refetch"

const ALL = "all"

// Hiding resolved failures is the default, so only showing them takes a param.
function parseFilters(params: URLSearchParams): {
  state: JobState | undefined
  unresolved: boolean
} {
  return {
    state: FINISHED_JOB_STATES.find((s) => s === params.get("state")),
    unresolved: params.get("resolved") !== "show",
  }
}

// The finished list's filters: one state or all, and whether resolved failures hide.
function StateMenu({
  state,
  unresolved,
  onChange,
}: {
  state: JobState | undefined
  unresolved: boolean
  onChange: (key: "state" | "resolved", value: string | undefined) => void
}) {
  const shown = `${state ?? "All"}${unresolved ? "" : ", resolved too"}`
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="sm" variant="outline" aria-label={`State: ${shown}`}>
          {shown}
          <ChevronDownIcon />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-44">
        <DropdownMenuRadioGroup
          value={state ?? ALL}
          onValueChange={(v) => onChange("state", v === ALL ? undefined : v)}
        >
          <DropdownMenuRadioItem value={ALL}>All</DropdownMenuRadioItem>
          {FINISHED_JOB_STATES.map((s) => (
            <DropdownMenuRadioItem key={s} value={s}>
              {s}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        <DropdownMenuSeparator />
        <DropdownMenuCheckboxItem
          checked={unresolved}
          onCheckedChange={(on) => onChange("resolved", on ? undefined : "show")}
        >
          Hide resolved
        </DropdownMenuCheckboxItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

// Archive and replace jobs across every channel, in the channel page's layout: the
// running downloads, the queue in dispatch order, then the finished runs.
export function DownloadsPage() {
  const [params, setParams] = useSearchParams()
  const { state, unresolved } = parseFilters(params)
  const [queuedPage, setQueuedPage] = usePageParam("qpage")
  const [recentPage, setRecentPage] = usePageParam("fpage")

  const running = useQuery({
    queryKey: queryKeys.runningJobs(),
    queryFn: () => api.jobs({ kind: DOWNLOAD_KINDS, state: ["running"] }),
    refetchInterval: (q) => refetchMs(Boolean(q.state.data?.length)),
  })
  const busy = (running.data?.length ?? 0) > 0
  const queued = useQuery({
    queryKey: queryKeys.queuedJobs("all", queuedPage),
    queryFn: () =>
      api.jobPage({
        kind: DOWNLOAD_KINDS,
        state: ["queued"],
        order: "dispatch",
        limit: JOB_PAGE,
        offset: (queuedPage - 1) * JOB_PAGE,
      }),
    placeholderData: keepPreviousData,
    refetchInterval: refetchMs(busy),
  })
  const recent = useQuery({
    queryKey: queryKeys.allRecentJobs({ state, unresolved, page: recentPage }),
    queryFn: () =>
      api.jobPage({
        kind: DOWNLOAD_KINDS,
        state: state ? [state] : FINISHED_JOB_STATES,
        unresolved: unresolved || undefined,
        limit: JOB_PAGE,
        offset: (recentPage - 1) * JOB_PAGE,
      }),
    placeholderData: keepPreviousData,
    refetchInterval: refetchMs(busy),
  })
  const queuedShown = shownData(queued)

  // A filter change starts the finished list over at its first page.
  function update(key: "state" | "resolved", value: string | undefined) {
    // A menu reports the choice it already shows, too.
    if ((value ?? null) === params.get(key)) return
    const next = new URLSearchParams(params)
    if (value === undefined) next.delete(key)
    else next.set(key, value)
    next.delete("fpage")
    setParams(next)
  }

  return (
    <Page>
      <PageSection title="Downloading now">
        <QueryState query={running}>
          {(jobs) =>
            jobs.length === 0 ? (
              <p className="p-3 text-sm text-muted-foreground">Nothing is downloading.</p>
            ) : (
              <ul className="flex flex-col divide-y">
                {jobs.map((j) => (
                  <RunningJob key={j.id} job={j} withChannel />
                ))}
              </ul>
            )
          }
        </QueryState>
      </PageSection>
      <PageSection
        title={`Queued${queuedShown ? ` (${formatCount(queuedShown.total)})` : ""}, next first`}
      >
        <QueryState query={queued}>
          {(page) => (
            <>
              {page.total === 0 ? (
                <p className="p-3 text-sm text-muted-foreground">Nothing waits.</p>
              ) : (
                <JobList label="Queued" jobs={page.items} withChannel />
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
      </PageSection>
      <PageSection
        title="Finished"
        actions={<StateMenu state={state} unresolved={unresolved} onChange={update} />}
      >
        <QueryState query={recent}>
          {(page) => (
            <>
              <JobList
                label="Finished"
                jobs={page.items}
                withChannel
                empty="No finished job."
              />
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
      </PageSection>
    </Page>
  )
}
