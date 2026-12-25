// One thing the user changed in a form: a field's new value, or whether a list
// field holds a word. Per word, a change to a list applies to any version of it.
export interface Edit<F> {
  field: keyof F
  word?: string
  value: unknown
}

// True when `form` already shows what the edit asks for.
export function holds<F>({ field, word, value }: Edit<F>, form: F): boolean {
  if (word === undefined) return form[field] === value
  return (form[field] as string[]).includes(word) === value
}

export function applyEdits<F extends object>(stored: F, edits: Edit<F>[]): F {
  const form = { ...stored } as Record<keyof F, unknown>
  for (const edit of edits) {
    const { field, word, value } = edit
    if (holds(edit, form as F)) continue
    if (word === undefined) form[field] = value
    else {
      const words = form[field] as string[]
      form[field] = value ? [...words, word] : words.filter((w) => w !== word)
    }
  }
  return form as F
}

// The edits after the user changed `form` by `patch`. A changed field or word
// replaces its earlier edit, and the other edits stay the same objects.
export function addEdits<F extends object>(edits: Edit<F>[], form: F, patch: Partial<F>): Edit<F>[] {
  const added: Edit<F>[] = []
  for (const field of Object.keys(patch) as (keyof F)[]) {
    const [before, after] = [form[field], patch[field]]
    if (Array.isArray(before) && Array.isArray(after)) {
      for (const word of after) if (!before.includes(word)) added.push({ field, word, value: true })
      for (const word of before) if (!after.includes(word)) added.push({ field, word, value: false })
    } else added.push({ field, value: after })
  }
  const replaced = (e: Edit<F>) => added.some((a) => a.field === e.field && a.word === e.word)
  return [...edits.filter((e) => !replaced(e)), ...added]
}
