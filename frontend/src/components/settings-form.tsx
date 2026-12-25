import { useState, type FormEvent, type ReactNode } from "react"
import {
  notifyManager,
  useIsMutating,
  useMutation,
  useQueryClient,
  type QueryKey,
} from "@tanstack/react-query"

import { ErrorBox } from "@/components/query-state"
import { Button } from "@/components/ui/button"
import { useUnsavedChanges } from "@/hooks/use-unsaved-changes"

function keysOf<T extends object>(value: T) {
  return Object.keys(value) as (keyof T)[]
}

// "5.0" and "5" are one number, and the words of a list have no order.
function sameValue(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) && Array.isArray(b))
    return a.length === b.length && a.every((item) => b.includes(item))
  if (a === b) return true
  return typeof a === "string" && typeof b === "string" && a !== "" && b !== "" && Number(a) === Number(b)
}

// A form over stored settings. It holds only what the user changed, so a refetch
// updates the other fields and never a changed one. The save bar shows while a
// value differs from the stored one, and leaving the page asks until then.
export function SettingsForm<F extends object, B extends object, D>({
  stored,
  toBody,
  save,
  queryKey,
  children,
}: {
  // The stored values, in the shape the fields edit.
  stored: F
  // The request body, or the message for the first rule the form breaks.
  toBody: (form: F) => B | string
  // Resolves to the new data under `queryKey`.
  save: (body: B) => Promise<D>
  // Also the mutation key of every other save of the same settings: one runs at a time.
  queryKey: QueryKey
  children: (form: F, change: (patch: Partial<F>) => void) => ReactNode
}) {
  const queryClient = useQueryClient()
  const [edits, setEdits] = useState<Partial<F>>({})
  // What the last save came to. The next edit clears it.
  const [outcome, setOutcome] = useState<"saved" | Error | null>(null)
  const form: F = { ...stored, ...edits }
  const count = keysOf(edits).filter((k) => !sameValue(edits[k], stored[k])).length
  useUnsavedChanges(count > 0)

  const mutation = useMutation({
    mutationKey: queryKey,
    mutationFn: ({ body }: { body: B; sent: F }) => save(body),
    onSuccess: async (data, { sent }) => {
      // A refetch from before the save would bring the old values back.
      await queryClient.cancelQueries({ queryKey })
      // In one batch, so no render shows the old values without the edits.
      notifyManager.batch(() => {
        queryClient.setQueryData(queryKey, data)
        notifyManager.schedule(() => {
          // What the user typed while the save ran stays an edit.
          setEdits((now) => {
            const rest = { ...now }
            for (const k of keysOf(rest)) if (rest[k] === sent[k]) delete rest[k]
            return rest
          })
          setOutcome("saved")
        })
      })
    },
    onError: setOutcome,
  })
  const saving = useIsMutating({ mutationKey: queryKey }) > 0

  function change(patch: Partial<F>) {
    const next = { ...edits, ...patch }
    // A field changed back follows the stored value again.
    for (const k of keysOf(patch)) if (next[k] === stored[k]) delete next[k]
    setEdits(next)
    setOutcome(null)
  }

  function discard() {
    setEdits({})
    setOutcome(null)
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    if (count === 0 || saving) return
    const body = toBody(form)
    if (typeof body === "string") {
      setOutcome(new Error(body))
      return
    }
    setOutcome(null)
    mutation.mutate({ body, sent: form })
  }

  return (
    <form onSubmit={submit} className="flex flex-col">
      {children(form, change)}
      {(count > 0 || outcome === "saved") && (
        <div
          data-slot="save-bar"
          className="sticky bottom-0 z-10 border-t bg-background px-4 py-3"
        >
          <div className="flex max-w-3xl flex-col gap-3">
            {outcome instanceof Error && <ErrorBox error={outcome} />}
            <div className="flex min-h-7 flex-wrap items-center gap-2">
              <span role="status" className="mr-auto text-sm">
                {count === 0 ? "Saved." : `${count} unsaved ${count === 1 ? "change" : "changes"}`}
              </span>
              {count > 0 && (
                <>
                  <Button type="button" size="sm" variant="outline" disabled={saving} onClick={discard}>
                    Discard
                  </Button>
                  <Button type="submit" size="sm" disabled={saving}>
                    Save
                  </Button>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </form>
  )
}
