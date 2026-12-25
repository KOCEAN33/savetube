import * as React from "react"
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts"

import { useIsMobile } from "@/hooks/use-mobile"
import type { DailyStat } from "@/lib/api"
import { byteAxis, formatBytes, formatCount, isoDay } from "@/lib/format"
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

const chartConfig = {
  bytes: {
    label: "Added",
    color: "var(--primary)",
  },
} satisfies ChartConfig

const RANGES = {
  "90d": { days: 90, label: "Last 3 months" },
  "30d": { days: 30, label: "Last 30 days" },
  "7d": { days: 7, label: "Last 7 days" },
}
type Range = keyof typeof RANGES
const RANGE_KEYS = Object.keys(RANGES) as Range[]

// "2026-12-18" as "12/18", the form `formatClock` gives a day.
const shortDay = (day: string) => day.slice(5).replace("-", "/")

export function AddedPerDayChart({ daily, timezone }: { daily: DailyStat[]; timezone: string }) {
  const isMobile = useIsMobile()
  const [chosen, setRange] = React.useState<Range>()
  const range = chosen ?? (isMobile ? "7d" : "90d")
  const { days, label } = RANGES[range]

  // The API omits days with nothing added, so fill the gaps with zero.
  const data = React.useMemo(() => {
    const byDay = new Map(daily.map((d) => [d.day, d]))
    return Array.from({ length: days }, (_, i) => {
      const day = isoDay(timezone, days - 1 - i)
      return { day, bytes: byDay.get(day)?.bytes ?? 0, count: byDay.get(day)?.count ?? 0 }
    })
  }, [daily, days, timezone])
  const axis = byteAxis(Math.max(...data.map((d) => d.bytes)))

  return (
    <Card className="@container/card">
      <CardHeader>
        <CardTitle>Added per day</CardTitle>
        <CardDescription className="col-span-full">
          Completed downloads, {label.toLowerCase()}
        </CardDescription>
        <CardAction className="row-span-1">
          <ToggleGroup
            type="single"
            value={range}
            // Radix sends "" when the chosen item is clicked again.
            onValueChange={(v) => v && setRange(v as Range)}
            variant="outline"
            className="hidden *:data-[slot=toggle-group-item]:px-4! @[767px]/card:flex"
          >
            {RANGE_KEYS.map((key) => (
              <ToggleGroupItem key={key} value={key}>
                {RANGES[key].label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <Select value={range} onValueChange={(v) => setRange(v as Range)}>
            <SelectTrigger
              className="flex w-36 @[767px]/card:hidden"
              size="sm"
              aria-label="Chart range"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent className="rounded-xl">
              {RANGE_KEYS.map((key) => (
                <SelectItem key={key} value={key} className="rounded-lg">
                  {RANGES[key].label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </CardAction>
      </CardHeader>
      <CardContent className="px-2 pt-4 sm:px-6 sm:pt-6">
        <ChartContainer
          config={chartConfig}
          className="aspect-auto h-[250px] w-full [&_.recharts-surface]:rounded-md [&_.recharts-surface]:focus-visible:ring-3 [&_.recharts-surface]:focus-visible:ring-ring/50"
        >
          <BarChart data={data} aria-label={`Added per day, ${label.toLowerCase()}`}>
            <CartesianGrid vertical={false} />
            <XAxis
              dataKey="day"
              tickLine={false}
              axisLine={false}
              tickMargin={8}
              minTickGap={range === "7d" ? 4 : 32}
              interval="preserveEnd"
              tickFormatter={shortDay}
            />
            <YAxis
              width="auto"
              tickLine={false}
              axisLine={false}
              tickMargin={8}
              ticks={axis.ticks}
              domain={[0, axis.ticks.at(-1) || 1]}
              tickFormatter={axis.label}
            />
            <ChartTooltip
              content={
                <ChartTooltipContent
                  labelFormatter={(value) => shortDay(String(value))}
                  formatter={(value, _name, item) => {
                    const count = item.payload?.count ?? 0
                    return `${formatBytes(Number(value))}, ${formatCount(count)} ${count === 1 ? "video" : "videos"}`
                  }}
                />
              }
            />
            <Bar
              dataKey="bytes"
              fill="var(--color-bytes)"
              // A small day beside a huge one would read as a day with nothing added.
              minPointSize={(bytes) => (bytes ? 2 : 0)}
            />
          </BarChart>
        </ChartContainer>
      </CardContent>
    </Card>
  )
}
