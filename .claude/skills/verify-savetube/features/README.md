# savetube verification map

The maintained source for proving the user-facing behavior of savetube. Read this index, then use the matching feature file as the recipe.

## Baseline

- The instance comes from `e2e/instance.sh up "$RUN"` and passes `e2e/instance.sh doctor "$RUN"`. Never drive an instance this run did not start.
- `$base` comes from `. "$RUN/instance.env"`.
- `pw` stands for `.claude/skills/verify-savetube/scripts/pw "$RUN"`. The first command of a session is `pw open "$base/" --browser=chrome`.
- Every recipe starts from a fresh seed unless its preconditions say otherwise.

## Driving conventions

- Target by role and accessible name first, then by id. Never by ref, position, or copy text outside a name.
- Treat every command as literal. Keep quoted names and flags unchanged.
- After each action, read the state the step names before the next action. A step whose state does not appear is a failed journey: report it, and put the reason in that feature's `Gotchas`. Never weaken the step.

## Proof and skip reporting

- `SKILL.md` § Evidence lists what a proof holds and where it goes.
- Record the feature id and the entry point with every artifact name or report line.
- Report an unreachable path with the command tried and the precondition that was missing.
- An entry point not driven is reported as not driven, never as covered by another path.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph on the user-visible behavior, then exactly four H2 sections in this order.

1. `Sub-features`: short ids, one line per behavior.
2. `How to get to it (user POV)`: every user entry point.
3. `Driving it with pw`: `Preconditions:` first, then labeled bullets that pair a user action with its exact command and the observable result.
4. `Gotchas`: traps that waste or invalidate a run.

The map holds user paths, stable handles, required state, commands, and observable proof. Implementation detail stays in the code.

## Features

- [Home](./home.md): the Needs attention lines with Dismiss, the chart of bytes added per day, the storage table, and the waiting sources.
- [Downloads](./downloads.md): the running download, the queue, the finished list with its State menu, what happens next to a failure, and its retry and dismissal. The channel page's Downloads tab shows the same rows.
- [Live](./live.md): the scheduled streams, the record jobs, and the dismissal of a missed recording.
- [Videos](./videos.md): the video list, its search, filters and sorting, and opening a video from a row.
- [Channel page](./channel.md): the tabs with their search and sort, the return from a video, the channel's settings, and the question before leaving with unsaved changes.
- [Video page](./video.md): playback of a stored video, the wide and narrow player, the link back, and the format watch card with its replace pick.
- [Settings](./settings.md): the download limits form, its save bar, and the question before leaving with unsaved changes.
- [Encode](./encode.md): the re-encoding switch and settings, the two job lists, and a failed row's details.
- [Shell](./shell.md): the header, the sidebar, tab titles, failed loads, paging, and the stacked rows of a narrow window.
