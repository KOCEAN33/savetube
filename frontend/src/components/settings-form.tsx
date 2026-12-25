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
import { ApiError } from "@/lib/api"
import { addEdits, applyEdits, holds, type Edit } from "@/lib/edits"

const WAITING = "aria-disabled:pointer-events-none aria-disabled:opacity-50"

// "5.0" and "5" are one number.
function sameNumber(a: unknown, b: unknown): boolean {
  return typeof a === "string" && typeof b === "string" && a !== "" && b !== "" && Number(a) === Number(b)
}

// A form over stored settings. It holds only what the user changed, so a refetch
// updates the rest and never a change. The save bar shows while a value differs
// from the stored one, and leaving the page asks until then.
export function SettingsForm<D, F extends object, B extends object>({
  data,
  toForm,
  toBody,
  load,
  save,
  store,
  queryKey,
  children,
}: {
  // The stored settings, as the API answers them.
  data: D
  // The stored values, in the shape the fields edit.
  toForm: (data: D) => F
  // The request body, or the message for the first rule the form breaks.
  toBody: (form: F, data: D) => B | string
  load: () => Promise<D>
  save: (body: B) => Promise<D>
  // Puts what the API answered to a load or a save in the query cache.
  store: (data: D) => void
  // The prefix of every query that holds these settings, and the mutation key of
  // every save of them: one runs at a time.
  queryKey: QueryKey
  children: (form: F, change: (patch: Partial<F>) => void) => ReactNode
}) {
  const queryClient = useQueryClient()
  const [edits, setEdits] = useState<Edit<F>[]>([])
  // What the last save came to. The next edit clears it.
  const [outcome, setOutcome] = useState<"saved" | Error | null>(null)

  const mutation = useMutation({
    mutationKey: queryKey,
    mutationFn: async (sent: Edit<F>[]) => {
      // The body holds every field, so it starts from what is stored now and not
      // from the last refetch. Another device may have saved in between.
      const current = await load()
      const body = toBody(applyEdits(toForm(current), sent), current)
      if (typeof body === "string") {
        // The message is about the values just read, so the fields show them too.
        store(current)
        throw new Error(body)
      }
      return save(body)
    },
    onSuccess: async (saved, sent) => {
      // A refetch from before the save would bring the old values back.
      await queryClient.cancelQueries({ queryKey })
      // In one batch, so no render shows the old values without the edits.
      notifyManager.batch(() => {
        store(saved)
        notifyManager.schedule(() => {
          setEdits((now) => now.filter((e) => !sent.includes(e)))
          setOutcome("saved")
        })
      })
    },
    // The login wall reports the end of the session.
    onError: (e) => setOutcome(e instanceof ApiError && e.status === 401 ? null : e),
  })
  const saving = useIsMutating({ mutationKey: queryKey }) > 0

  const stored = toForm(data)
  // An edit that the stored values hold goes, or a later refetch would bring it back.
  // While a save runs it stays: the save may store another value over it.
  const live = mutation.isPending ? edits : edits.filter((e) => !holds(e, stored))
  if (live.length !== edits.length) setEdits(live)
  const form = applyEdits(stored, live)
  const changed = live.filter((e) => mutation.isPending || !sameNumber(e.value, stored[e.field]))
  const count = new Set(changed.map((e) => e.field)).size
  useUnsavedChanges(count > 0)

  function change(patch: Partial<F>) {
    setEdits(addEdits(live, form, patch))
    setOutcome(null)
  }

  function discard() {
    if (saving) return
    setEdits([])
    setOutcome(null)
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    if (count === 0 || saving) return
    setOutcome(null)
    mutation.mutate(live)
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
              {/* aria-disabled, because a disabled button loses the focus for good. */}
              {count > 0 && (
                <>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className={WAITING}
                    aria-disabled={saving}
                    onClick={discard}
                  >
                    Discard
                  </Button>
                  <Button type="submit" size="sm" className={WAITING} aria-disabled={saving}>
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
