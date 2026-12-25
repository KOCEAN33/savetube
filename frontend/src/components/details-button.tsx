import { ChevronDownIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

// Opens a row's details. `controls` is the id of the element that holds them while open.
export function DetailsButton({
  label,
  open,
  controls,
  onToggle,
}: {
  label: string | undefined
  open: boolean
  controls: string
  onToggle: () => void
}) {
  return (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label={label}
      aria-expanded={open}
      aria-controls={open ? controls : undefined}
      onClick={onToggle}
    >
      <ChevronDownIcon className={cn("transition-transform", open && "rotate-180")} />
    </Button>
  )
}
