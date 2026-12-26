import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Link, useSearchParams } from "react-router"

import { ErrorBox } from "@/components/query-state"
import { SettingsForm } from "@/components/settings-form"
import { TitlePreview, WordListEditor, WordSuggestions } from "@/components/source-words"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { UnmountedByContext } from "@/hooks/use-unsaved-changes"
import { api, mutations, type Channel, type Source, type TitleWords } from "@/lib/api"
import {
  KEEP_ALL_HINT,
  KEEP_ALL_LABEL,
  MEMBERS_ALL_HINT,
  MEMBERS_ALL_LABEL,
  PLAYLISTS_PASS_HINT,
  PLAYLISTS_PASS_LABEL,
  sourceLabel,
} from "@/lib/channel"
import { queryKeys } from "@/lib/query-keys"
import { EXCLUDE_HINT, INCLUDE_HINT, addWord, type WordList } from "@/lib/words"
import { storeChannel, storeSources } from "@/pages/channel/stored"

type WordTarget = "channel" | "global"

type ChannelWords = TitleWords & Pick<Channel, "members_all" | "playlists_pass" | "keep_all">

const WORD_FLAGS = [
  { key: "members_all", label: MEMBERS_ALL_LABEL, hint: MEMBERS_ALL_HINT },
  { key: "playlists_pass", label: PLAYLISTS_PASS_LABEL, hint: PLAYLISTS_PASS_HINT },
  { key: "keep_all", label: KEEP_ALL_LABEL, hint: KEEP_ALL_HINT },
] as const

// The source whose own words and preview show. Another one unmounts their form.
const SOURCE_PARAM = "source"
const UNMOUNTED_BY = ["tab", SOURCE_PARAM]

async function loadSource(id: number): Promise<Source> {
  const source = (await api.sources()).find((s) => s.id === id)
  if (!source) throw new Error("This source is no longer stored.")
  return source
}

function SourcePreview({ source }: { source: Source }) {
  const queryClient = useQueryClient()
  const own = source.include_words.length + source.exclude_words.length > 0
  return (
    <SettingsForm
      data={source}
      toForm={({ include_words, exclude_words }) => ({ include_words, exclude_words })}
      toBody={(words) => words}
      load={() => loadSource(source.id)}
      save={(words) => mutations.updateSource(source.id, words)}
      store={(saved) => storeSources(queryClient, [saved])}
      queryKey={queryKeys.sources()}
    >
      {(words, change) => (
        <div className="flex flex-col gap-4 px-4 pb-2">
          <details className="rounded-md border p-3" open={own}>
            <summary className="cursor-pointer text-sm font-medium">
              Words for {sourceLabel(source)} only
            </summary>
            <div className="mt-3 flex flex-col gap-4">
              <WordListEditor
                id="source-include"
                label="Include words"
                hint={INCLUDE_HINT}
                words={words.include_words}
                onChange={(include_words) => change({ include_words })}
              />
              <WordListEditor
                id="source-exclude"
                label="Exclude words"
                hint={EXCLUDE_HINT}
                words={words.exclude_words}
                onChange={(exclude_words) => change({ exclude_words })}
              />
            </div>
          </details>
          <TitlePreview sourceId={source.id} words={words} />
        </div>
      )}
    </SettingsForm>
  )
}

export function WordsSection({ channel, sources }: { channel: Channel; sources: Source[] }) {
  const queryClient = useQueryClient()
  const globalWords = useQuery({ queryKey: queryKeys.words(), queryFn: api.globalWords })
  const [target, setTarget] = useState<WordTarget>("channel")
  const previewable = sources.filter((s) => s.kind !== "playlists")
  const [params, setParams] = useSearchParams()
  const previewed =
    previewable.find((s) => String(s.id) === params.get(SOURCE_PARAM)) ?? previewable[0]
  // Channel words, word flags and global lists save on every change: the preview merges
  // their stored state.
  const saveChannel = useMutation({
    mutationFn: (body: ChannelWords) => mutations.updateChannel(channel.id, body),
    onSuccess: (updated) => {
      storeChannel(queryClient, updated)
      queryClient.invalidateQueries({ queryKey: queryKeys.titlePreviews() })
    },
  })
  const saveGlobal = useMutation({
    mutationFn: mutations.replaceGlobalWords,
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.words(), updated)
      queryClient.invalidateQueries({ queryKey: queryKeys.titlePreviews() })
    },
  })
  const channelWords: ChannelWords = saveChannel.isPending
    ? saveChannel.variables
    : {
        include_words: channel.include_words,
        exclude_words: channel.exclude_words,
        members_all: channel.members_all,
        playlists_pass: channel.playlists_pass,
        keep_all: channel.keep_all,
      }
  const writing = saveChannel.isPending || saveGlobal.isPending
  const present = new Map<string, WordList>()
  for (const lists of [globalWords.data, channelWords]) {
    if (!lists) continue
    for (const list of ["include_words", "exclude_words"] as const) {
      for (const w of lists[list]) {
        if (!present.has(w.toLowerCase())) present.set(w.toLowerCase(), list)
      }
    }
  }

  function preview(sourceId: string) {
    const next = new URLSearchParams(params)
    next.set(SOURCE_PARAM, sourceId)
    setParams(next, { replace: true })
  }

  function addSuggestion(word: string, list: WordList) {
    if (target === "channel") {
      saveChannel.mutate({ ...channelWords, [list]: addWord(channelWords[list], word) })
    } else if (globalWords.data) {
      saveGlobal.mutate({ ...globalWords.data, [list]: addWord(globalWords.data[list], word) })
    }
  }

  return (
    <div className="grid grid-cols-1 gap-6 p-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      <div className="flex flex-col gap-5">
        <WordListEditor
          id="channel-include"
          label="Include words"
          hint={`${INCLUDE_HINT} Saved on each change.`}
          words={channelWords.include_words}
          disabled={writing}
          onChange={(include_words) => saveChannel.mutateAsync({ ...channelWords, include_words })}
        />
        <WordListEditor
          id="channel-exclude"
          label="Exclude words"
          hint={`${EXCLUDE_HINT} Saved on each change.`}
          words={channelWords.exclude_words}
          disabled={writing}
          onChange={(exclude_words) => saveChannel.mutateAsync({ ...channelWords, exclude_words })}
        />
        {WORD_FLAGS.map((f) => (
          <div key={f.key} className="flex flex-col gap-2">
            <Label className="font-normal">
              <Checkbox
                checked={channelWords[f.key]}
                disabled={writing}
                onCheckedChange={(on) =>
                  saveChannel.mutate({ ...channelWords, [f.key]: on === true })
                }
              />
              {f.label}
            </Label>
            <p className="text-xs text-muted-foreground">{f.hint}</p>
          </div>
        ))}
        {saveChannel.isError && <ErrorBox error={saveChannel.error} />}
        {saveGlobal.isError && <ErrorBox error={saveGlobal.error} />}
        <p className="text-xs wrap-anywhere text-muted-foreground">
          {globalWords.data &&
            `Global words also apply: include ${globalWords.data.include_words.join(", ") || "none"}, exclude ${globalWords.data.exclude_words.join(", ") || "none"}. `}
          <Link className="underline" to="/settings">
            Edit them in Settings.
          </Link>
        </p>
        <WordSuggestions
          channelId={channel.id}
          onAdd={addSuggestion}
          disabled={writing}
          present={present}
          target={
            <ToggleGroup
              type="single"
              size="sm"
              variant="outline"
              aria-label="Add suggestions to"
              value={target}
              onValueChange={(v) => v && setTarget(v as WordTarget)}
            >
              <ToggleGroupItem value="channel">This channel</ToggleGroupItem>
              <ToggleGroupItem value="global">Global</ToggleGroupItem>
            </ToggleGroup>
          }
        />
      </div>
      <div className="flex min-w-0 flex-col gap-3">
        {previewed ? (
          <>
            <div className="flex items-center gap-2">
              <Label htmlFor="preview-source" className="shrink-0">
                Preview of
              </Label>
              <Select
                value={String(previewed.id)}
                onValueChange={preview}
              >
                <SelectTrigger id="preview-source" size="sm" className="w-64 min-w-0 shrink">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {previewable.map((s) => (
                    <SelectItem key={s.id} value={String(s.id)}>
                      {sourceLabel(s)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <UnmountedByContext value={UNMOUNTED_BY}>
              <div className="-mx-4">
                <SourcePreview key={previewed.id} source={previewed} />
              </div>
            </UnmountedByContext>
          </>
        ) : (
          <p className="text-xs text-muted-foreground">No source to preview yet.</p>
        )}
      </div>
    </div>
  )
}
