import { useState, type ReactNode } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Link } from "react-router"

import { Clock } from "@/components/clock"
import { Page, PageSection, QueryState } from "@/components/query-state"
import { SettingsForm } from "@/components/settings-form"
import { WordListEditor } from "@/components/source-words"
import { Badge } from "@/components/ui/badge"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import {
  api,
  mutations,
  type Channel,
  type DownloadSettings,
  type CookieProfile,
  type DownloadSettingsIn,
  type TitleWords,
} from "@/lib/api"
import { profileLabel } from "@/lib/profiles"
import { queryKeys } from "@/lib/query-keys"
import { COMMON_SUBTITLE_LANGS, getSubtitleLang, setSubtitleLang } from "@/lib/subtitles"
import { EXCLUDE_HINT, INCLUDE_HINT } from "@/lib/words"

const BYTES_PER_MB = 1_000_000
// A Select item needs a non-empty value, so "no profile" gets its own.
const NO_PROFILE = "__none__"
const SUBTITLES_OFF = "__off__"
const SUBTITLES_OTHER = "__other__"

interface FormState {
  max_concurrent: string
  rate_mb: string
  window_start: string
  window_end: string
  window_enabled: boolean
  daily_limit: string
  cookie_profile: string | null
}

function toForm(s: DownloadSettings): FormState {
  return {
    max_concurrent: String(s.max_concurrent),
    rate_mb: s.rate_limit_bytes === null ? "" : String(s.rate_limit_bytes / BYTES_PER_MB),
    window_start: s.window_start ?? "",
    window_end: s.window_end ?? "",
    window_enabled: s.window_enabled,
    daily_limit: s.daily_limit === null ? "" : String(s.daily_limit),
    cookie_profile: s.cookie_profile,
  }
}

// Returns the request body, or the message for the first rule the form breaks.
function toBody(f: FormState): DownloadSettingsIn | string {
  const max_concurrent = Number(f.max_concurrent)
  if (!Number.isInteger(max_concurrent) || max_concurrent < 1 || max_concurrent > 10)
    return "Downloads at once must be 1 to 10."
  let rate: number | null = null
  if (f.rate_mb.trim() !== "") {
    const mb = Number(f.rate_mb)
    if (!Number.isFinite(mb) || mb <= 0) return "Speed per download must be a positive number, or empty."
    rate = Math.max(1, Math.round(mb * BYTES_PER_MB))
  }
  const start = f.window_start || null
  const end = f.window_end || null
  if ((start === null) !== (end === null))
    return "Set both window start and end, or leave both empty."
  if (start !== null && start === end) return "Window start and end must differ."
  if (f.window_enabled && start === null) return "Set the window start and end to use the window."
  let daily: number | null = null
  if (f.daily_limit.trim() !== "") {
    daily = Number(f.daily_limit)
    if (!Number.isInteger(daily) || daily < 1)
      return "Downloads per day must be a whole number of at least 1, or empty."
  }
  return {
    max_concurrent,
    rate_limit_bytes: rate,
    window_start: start,
    window_end: end,
    window_enabled: f.window_enabled,
    daily_limit: daily,
    cookie_profile: f.cookie_profile,
  }
}

// One setting: its name and a hint, then its control, side by side where the width allows.
function SettingRow({
  label,
  htmlFor,
  hint,
  children,
}: {
  label: string
  // The control's id. Leave out where the row holds several controls.
  htmlFor?: string
  hint?: string
  children: ReactNode
}) {
  return (
    <div className="grid gap-2 p-4 @2xl/main:grid-cols-[17.5rem_minmax(0,1fr)] @2xl/main:gap-8">
      <div className="flex flex-col gap-1">
        {htmlFor ? (
          <Label htmlFor={htmlFor}>{label}</Label>
        ) : (
          <span className="text-sm leading-none font-medium">{label}</span>
        )}
        {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      </div>
      <div className="flex min-w-0 flex-col gap-2">{children}</div>
    </div>
  )
}

function DownloadSettingsForm({
  settings,
  profiles,
}: {
  settings: DownloadSettings
  profiles: CookieProfile[]
}) {
  const queryClient = useQueryClient()
  const today =
    settings.daily_limit === null
      ? `${settings.downloaded_today} today`
      : `${settings.downloaded_today} of ${settings.daily_limit} today`
  return (
    <SettingsForm
      data={settings}
      toForm={toForm}
      toBody={toBody}
      load={api.downloadSettings}
      save={mutations.replaceDownloadSettings}
      store={(saved) => queryClient.setQueryData(queryKeys.downloadSettings(), saved)}
      queryKey={queryKeys.downloadSettings()}
    >
      {(form, change) => (
        <div className="divide-y">
          <SettingRow label="Downloads at once" htmlFor="dl-concurrent">
            <Input
              id="dl-concurrent"
              type="number"
              min={1}
              max={10}
              required
              className="w-60 max-w-full"
              value={form.max_concurrent}
              onChange={(e) => change({ max_concurrent: e.target.value })}
            />
          </SettingRow>
          <SettingRow label="Speed per download" htmlFor="dl-rate" hint="Empty means no limit">
            <div className="relative w-60 max-w-full">
              <Input
                id="dl-rate"
                type="number"
                min={0}
                step="any"
                placeholder="unlimited"
                className="pr-14"
                aria-describedby="dl-rate-unit"
                value={form.rate_mb}
                onChange={(e) => change({ rate_mb: e.target.value })}
              />
              <span
                id="dl-rate-unit"
                className="pointer-events-none absolute inset-y-0 right-2.5 flex items-center text-sm text-muted-foreground"
              >
                MB/s
              </span>
            </div>
          </SettingRow>
          <SettingRow label="Downloads per day" htmlFor="dl-daily" hint={today}>
            <Input
              id="dl-daily"
              type="number"
              min={1}
              step={1}
              placeholder="unlimited"
              className="w-60 max-w-full"
              value={form.daily_limit}
              onChange={(e) => change({ daily_limit: e.target.value })}
            />
          </SettingRow>
          <SettingRow
            label={`Download window (${settings.timezone})`}
            hint="Downloads start only inside the window, which may cross midnight. A running download finishes. Live recordings ignore the window and the limits above."
          >
            <div className="flex items-center gap-2">
              <Checkbox
                id="dl-window-enabled"
                checked={form.window_enabled}
                onCheckedChange={(on) => change({ window_enabled: on === true })}
              />
              <Label htmlFor="dl-window-enabled">Use the window</Label>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                aria-label="Window start"
                type="time"
                className="max-w-40 min-w-34 flex-1"
                value={form.window_start}
                onChange={(e) => change({ window_start: e.target.value })}
              />
              <span className="text-sm">to</span>
              <Input
                aria-label="Window end"
                type="time"
                className="max-w-40 min-w-34 flex-1"
                value={form.window_end}
                onChange={(e) => change({ window_end: e.target.value })}
              />
            </div>
          </SettingRow>
          <SettingRow
            label="General cookie profile"
            htmlFor="dl-cookie-profile"
            hint="For every poll, live check and download that is not members-only. Use a throwaway account: a bot check costs that account at worst. Members-only videos use a profile whose membership a check confirmed."
          >
            <Select
              value={form.cookie_profile ?? NO_PROFILE}
              onValueChange={(v) => change({ cookie_profile: v === NO_PROFILE ? null : v })}
            >
              <SelectTrigger id="dl-cookie-profile" className="w-96 max-w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={NO_PROFILE}>None (cookie-free)</SelectItem>
                {profiles.map((p) => (
                  <SelectItem key={p.name} value={p.name}>
                    {profileLabel(p.name, profiles)}
                  </SelectItem>
                ))}
                {form.cookie_profile !== null &&
                  !profiles.some((p) => p.name === form.cookie_profile) && (
                    <SelectItem value={form.cookie_profile}>{form.cookie_profile} (missing)</SelectItem>
                  )}
              </SelectContent>
            </Select>
          </SettingRow>
        </div>
      )}
    </SettingsForm>
  )
}

function GlobalWordsForm({ stored }: { stored: TitleWords }) {
  const queryClient = useQueryClient()

  function store(saved: TitleWords) {
    queryClient.setQueryData(queryKeys.words(), saved)
    void queryClient.invalidateQueries({ queryKey: queryKeys.titlePreviews() })
  }

  return (
    <SettingsForm
      data={stored}
      toForm={(words) => words}
      toBody={(words) => words}
      load={api.globalWords}
      save={mutations.replaceGlobalWords}
      store={store}
      queryKey={queryKeys.words()}
    >
      {(words, change) => (
        <div className="flex flex-col gap-4 p-4">
          <p className="text-sm text-muted-foreground">
            Global words apply to every channel, merged with each channel's and source's own words.
          </p>
          <WordListEditor
            id="global-include"
            label="Include words"
            hint={INCLUDE_HINT}
            words={words.include_words}
            onChange={(include_words) => change({ include_words })}
          />
          <WordListEditor
            id="global-exclude"
            label="Exclude words"
            hint={EXCLUDE_HINT}
            words={words.exclude_words}
            onChange={(exclude_words) => change({ exclude_words })}
          />
        </div>
      )}
    </SettingsForm>
  )
}

function SubtitleLangForm() {
  const [lang, setLang] = useState(getSubtitleLang)
  const [other, setOther] = useState(
    () => lang !== null && !COMMON_SUBTITLE_LANGS.some(([code]) => code === lang),
  )

  function choose(next: string | null) {
    setLang(next)
    setSubtitleLang(next)
  }

  return (
    <div className="flex max-w-md flex-col gap-2 p-4">
      <Label htmlFor="subtitle-lang">Default subtitle language</Label>
      <p className="text-xs text-muted-foreground">
        A video opens with the subtitles in this language when it has them. The player&apos;s
        captions menu changes this default too. Stored in this browser only.
      </p>
      <Select
        value={other ? SUBTITLES_OTHER : (lang ?? SUBTITLES_OFF)}
        onValueChange={(v) => {
          setOther(v === SUBTITLES_OTHER)
          if (v !== SUBTITLES_OTHER) choose(v === SUBTITLES_OFF ? null : v)
        }}
      >
        <SelectTrigger id="subtitle-lang" className="w-64 max-w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={SUBTITLES_OFF}>Off</SelectItem>
          {COMMON_SUBTITLE_LANGS.map(([code, name]) => (
            <SelectItem key={code} value={code}>
              {name} ({code})
            </SelectItem>
          ))}
          <SelectItem value={SUBTITLES_OTHER}>Other code</SelectItem>
        </SelectContent>
      </Select>
      {other && (
        <Input
          aria-label="Subtitle language code"
          placeholder="yt-dlp language code, such as es"
          value={lang ?? ""}
          onChange={(e) => choose(e.target.value.trim() || null)}
        />
      )}
    </div>
  )
}

// Every membership result across channels, one column per present profile.
// The channel page shows the same results for one channel.
function MembershipTable({ channels, profiles }: { channels: Channel[]; profiles: CookieProfile[] }) {
  const checked = channels
    .filter((c) => c.memberships.length > 0)
    .sort((a, b) => a.name.localeCompare(b.name))
  return (
    <div className="flex flex-col gap-3 p-4">
      <p className="text-xs text-muted-foreground">
        A poll that lists a members-only video checks each profile against its channel, at most
        once a day. A channel without a listed members-only video is never checked.
      </p>
      {checked.length === 0 ? (
        <p className="text-sm text-muted-foreground">No membership checked yet.</p>
      ) : (
        <Table>
          <TableHeader className="bg-muted">
            <TableRow>
              <TableHead className="min-w-32">Channel</TableHead>
              {profiles.map((p) => (
                <TableHead key={p.name} className="min-w-32 whitespace-normal wrap-anywhere">
                  {profileLabel(p.name, profiles)}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {checked.map((c) => (
              <TableRow key={c.id}>
                <TableCell className="whitespace-normal wrap-anywhere">
                  <Link className="hover:underline" to={`/channels/${encodeURIComponent(c.id)}`}>
                    {c.name}
                  </Link>
                </TableCell>
                {profiles.map((p) => {
                  const m = c.memberships.find((x) => x.profile === p.name)
                  return (
                    <TableCell key={p.name}>
                      {m ? (
                        <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                          <Badge variant={m.is_member ? "default" : "secondary"}>
                            {m.is_member ? "member" : "not a member"}
                          </Badge>
                          <span className="text-xs text-muted-foreground">
                            <Clock iso={m.checked_at} />
                          </span>
                        </span>
                      ) : (
                        <span className="text-xs text-muted-foreground">not checked</span>
                      )}
                    </TableCell>
                  )
                })}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  )
}

export function SettingsPage() {
  const settings = useQuery({ queryKey: queryKeys.downloadSettings(), queryFn: api.downloadSettings })
  const profiles = useQuery({ queryKey: queryKeys.cookieProfiles(), queryFn: api.cookieProfiles })
  const words = useQuery({ queryKey: queryKeys.words(), queryFn: api.globalWords })
  const channels = useQuery({ queryKey: queryKeys.channels(), queryFn: api.channels })
  return (
    <Page>
      <div className="flex max-w-3xl flex-col gap-6">
        <PageSection title="Global title words">
          <QueryState query={words}>{(data) => <GlobalWordsForm stored={data} />}</QueryState>
        </PageSection>
        <PageSection title="Playback">
          <SubtitleLangForm />
        </PageSection>
        <PageSection title="Download limits">
          <QueryState query={settings}>
            {(data) => (
              <QueryState query={profiles}>
                {(list) => <DownloadSettingsForm settings={data} profiles={list} />}
              </QueryState>
            )}
          </QueryState>
        </PageSection>
      </div>
      <PageSection title="Memberships">
        <QueryState query={channels}>
          {(list) => (
            <QueryState query={profiles}>
              {(names) => <MembershipTable channels={list} profiles={names} />}
            </QueryState>
          )}
        </QueryState>
      </PageSection>
    </Page>
  )
}
