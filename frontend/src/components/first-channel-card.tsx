import { PlusIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"

export function FirstChannelCard({ onAdd }: { onAdd: () => void }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>No channels yet</CardTitle>
        <CardDescription>Add a YouTube channel to archive its videos and record its lives.</CardDescription>
      </CardHeader>
      <CardContent>
        <Button onClick={onAdd}>
          <PlusIcon />
          Add channel
        </Button>
      </CardContent>
    </Card>
  )
}
