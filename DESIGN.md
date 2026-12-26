---
version: alpha
name: savetube
description: One person checks what a YouTube archive downloads, records and stores, and fixes what failed.
colors:
  surface: "#ffffff"
  on-surface: "#0a0a0a"
  surface-muted: "#f5f5f5"
  on-surface-muted: "#6f6f6f"
  primary: "#171717"
  on-primary: "#fafafa"
  border: "#e5e5e5"
  input: "#8c8c8c"
  danger: "#c10007"
typography:
  label-sm:
    fontFamily: Geist Variable
    fontSize: 12px
    fontWeight: 400
    lineHeight: 16px
  body-md:
    fontFamily: Geist Variable
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
  title-md:
    fontFamily: Geist Variable
    fontSize: 16px
    fontWeight: 500
    lineHeight: 24px
  title-lg:
    fontFamily: Geist Variable
    fontSize: 18px
    fontWeight: 600
    lineHeight: 28px
  figure:
    fontFamily: Geist Variable
    fontSize: 24px
    fontWeight: 600
    lineHeight: 32px
rounded:
  md: 8px
  lg: 10px
  xl: 14px
  full: 9999px
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    typography: "{typography.body-md}"
    rounded: "{rounded.lg}"
    height: 32px
  button-outline:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.on-surface}"
    rounded: "{rounded.lg}"
    height: 32px
  badge-danger:
    textColor: "{colors.danger}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.full}"
    height: 20px
  table-head:
    backgroundColor: "{colors.surface-muted}"
    textColor: "{colors.on-surface}"
  text-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.on-surface-muted}"
  divider:
    backgroundColor: "{colors.border}"
    height: 1px
  field-border:
    backgroundColor: "{colors.input}"
    height: 1px
---

## Overview

The user opens Home to see whether anything needs them, then a list to act on it. Screens are dense: long lists of videos and jobs with titles in Japanese and Korean, read by scanning rows. The archive's thumbnails are the only pictures.

`frontend/src/index.css` holds the live tokens, in oklch. The hex values above are their sRGB equivalents, for tools that read this file.

## Colors

- **Primary** is the strongest ink, not a hue, because thumbnails already bring every hue to the page. It fills one main action per form or card, and the state badges that mean "on".
- **Danger** marks a failure, a pause, or a deletion, always with a word beside it. A pause counts, because a forgotten one stops the archive silently.
- **Warning** is the amber of the `warning` badge, for a state that may still fix itself.
- **Muted** surfaces hold table heads and card footers. Muted text holds times, counts and hints.
- **Input** borders are darker than dividers, so a field stands out from the lines of a list.
- The screens use the light theme. The `.dark` tokens come with the component set, and nothing turns them on.

## Typography

- One family, Geist, with the system's fonts for Japanese and Korean, which it lacks.
- Three weights: 400 for text, 500 for labels and row titles, 600 for section titles and figures.
- 14px is the size of lists and forms, so more rows fit. 12px holds a row's secondary facts and nothing smaller exists. Fields use 16px under the `md` width, where iOS zooms into smaller ones.
- Counts, sizes and times are `tabular-nums`, so columns line up.

## Layout

- Spacing steps: 4 and 8 inside a group, 12 and 16 as padding, 24 between sections.
- Lists take the full width. Forms stop at `max-w-3xl`, so a label stays near its field.
- A table that does not fit becomes stacked rows. Every page works in a 320px window.

## Elevation & Depth

- A surface at rest is flat with one 1px edge.
- `shadow-md` is for a menu, a select and the undo notice, and `shadow-lg` for a sheet and a submenu. Dialogs have a backdrop instead of a shadow.

## Shapes

- `rounded-lg` for buttons, fields and bordered sections, `rounded-md` for what sits inside one of those, `rounded-xl` for cards and dialogs, full for badges and avatars.

## Motion

- Menus and dialogs fade in 100ms, and the sidebar slides in 200ms. Nothing else moves, because the pages refresh by themselves and moving rows would hide what changed.
- `prefers-reduced-motion` turns every animation and transition off.

## Components

- `frontend/src/components/ui` holds the shadcn/ui set. Use a variant from there before a new class list.
- `PageSection` and `Page` in `components/query-state.tsx` frame each page. `SettingsForm` brings the save bar of every form. `StackedList` and `StackedRow` hold a list on a narrow page.
- A switch that can be undone acts at once and shows its reverse in the same place. Only a deletion of files or of a source asks first.

## Do's and Don'ts

- Do show a long title or name in full on hover when its row cuts it.
- Do say what failed next to the control that failed.
- Don't put a card inside a card.
- Don't write a sentence where a name, a number or a state says it.
