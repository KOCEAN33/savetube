import * as React from "react"
import {
  createColumnHelper,
  createSortedRowModel,
  FlexRender,
  rowSortingFeature,
  sortFn_text,
  tableFeatures,
  useTable,
  type SortingState,
} from "@tanstack/react-table"
import { ArrowDownIcon, ArrowUpIcon } from "lucide-react"
import { Link, useNavigate } from "react-router"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import type { StatsSummary } from "@/lib/api"
import { formatBytes, formatCount } from "@/lib/format"

const SHOWN = 10

export interface BreakdownRow {
  key: string
  name: string
  bytes: number
  count: number
  share: number
  // The channel page, or the videos page filtered to the type.
  href: string
}

const features = tableFeatures({
  rowSortingFeature,
  sortedRowModel: createSortedRowModel(),
})

const columnHelper = createColumnHelper<typeof features, BreakdownRow>()

const columns = columnHelper.columns([
  columnHelper.accessor("name", {
    header: "Name",
    sortFn: sortFn_text,
    cell: ({ row }) => (
      <Link
        className="line-clamp-2 min-w-16 font-medium whitespace-normal wrap-anywhere hover:underline"
        title={row.original.name}
        to={row.original.href}
      >
        {row.original.name}
      </Link>
    ),
  }),
  columnHelper.accessor("bytes", {
    header: "Size",
    cell: ({ row }) => formatBytes(row.original.bytes),
  }),
  columnHelper.accessor("count", {
    header: "Videos",
    cell: ({ row }) => formatCount(row.original.count),
  }),
  columnHelper.accessor("share", {
    header: "Share",
    cell: ({ row }) => (
      <Badge variant="outline" className="px-1.5 text-muted-foreground">
        {(row.original.share * 100).toFixed(1)}%
      </Badge>
    ),
  }),
])

function BreakdownTable({ data }: { data: BreakdownRow[] }) {
  const navigate = useNavigate()
  const [all, setAll] = React.useState(false)
  const [sorting, setSorting] = React.useState<SortingState>([
    { id: "bytes", desc: true },
  ])
  const table = useTable({
    features,
    data,
    columns,
    state: { sorting },
    getRowId: (row) => row.key,
    onSortingChange: setSorting,
  })
  const { rows } = table.getRowModel()

  return (
    <>
      <div className="overflow-clip rounded-lg border">
        <Table>
          <TableHeader className="bg-muted">
            {table.getHeaderGroups().map((headerGroup) => (
              <TableRow key={headerGroup.id}>
                {headerGroup.headers.map((header) => {
                  const sorted = header.column.getIsSorted()
                  return (
                    <TableHead
                      key={header.id}
                      colSpan={header.colSpan}
                      aria-sort={
                        sorted ? (sorted === "asc" ? "ascending" : "descending") : undefined
                      }
                    >
                      {header.isPlaceholder ? null : (
                        <button
                          type="button"
                          className="inline-flex min-h-6 items-center gap-1"
                          onClick={header.column.getToggleSortingHandler()}
                        >
                          <FlexRender header={header} />
                          {sorted === "asc" && <ArrowUpIcon className="size-3" />}
                          {sorted === "desc" && (
                            <ArrowDownIcon className="size-3" />
                          )}
                        </button>
                      )}
                    </TableHead>
                  )
                })}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {rows.length ? (
              (all ? rows : rows.slice(0, SHOWN)).map((row) => (
                <TableRow
                  key={row.id}
                  className="cursor-pointer"
                  onClick={(e) => {
                    // The name link navigates on its own.
                    if ((e.target as HTMLElement).closest("a")) return
                    navigate(row.original.href)
                  }}
                >
                  {row.getAllCells().map((cell) => (
                    <TableCell key={cell.id}>
                      <FlexRender cell={cell} />
                    </TableCell>
                  ))}
                </TableRow>
              ))
            ) : (
              <TableRow>
                <TableCell colSpan={columns.length} className="h-24 text-center">
                  No results.
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </div>
      {rows.length > SHOWN && (
        <Button variant="ghost" size="sm" className="self-start" onClick={() => setAll(!all)}>
          {all ? `Show first ${SHOWN}` : `Show all ${formatCount(rows.length)}`}
        </Button>
      )}
    </>
  )
}

function withShare(
  rows: Omit<BreakdownRow, "share">[],
  total: number
): BreakdownRow[] {
  return rows.map((r) => ({ ...r, share: total > 0 ? r.bytes / total : 0 }))
}

export function DataTable({ summary }: { summary: StatsSummary }) {
  const byChannel = withShare(
    summary.by_channel.map((c) => ({
      key: c.channel_id,
      name: c.name,
      href: `/channels/${encodeURIComponent(c.channel_id)}`,
      bytes: c.bytes,
      count: c.count,
    })),
    summary.total_bytes
  )
  const byType = withShare(
    summary.by_type.map((t) => ({
      key: t.type,
      name: t.type,
      href: `/videos?type=${encodeURIComponent(t.type)}`,
      bytes: t.bytes,
      count: t.count,
    })),
    summary.total_bytes
  )

  return (
    <Tabs defaultValue="channel" className="w-full flex-col justify-start gap-6">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 lg:px-6">
        <h2 className="font-heading text-base font-medium">Storage</h2>
        <TabsList>
          <TabsTrigger value="channel">
            By channel <Badge variant="secondary">{byChannel.length}</Badge>
          </TabsTrigger>
          <TabsTrigger value="type">
            By type <Badge variant="secondary">{byType.length}</Badge>
          </TabsTrigger>
        </TabsList>
      </div>
      <TabsContent
        value="channel"
        className="relative flex flex-col gap-4 px-4 lg:px-6"
      >
        <BreakdownTable data={byChannel} />
      </TabsContent>
      <TabsContent
        value="type"
        className="relative flex flex-col gap-4 px-4 lg:px-6"
      >
        <BreakdownTable data={byType} />
      </TabsContent>
    </Tabs>
  )
}
