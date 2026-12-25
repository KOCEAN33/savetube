import { useQuery, useQueryClient } from "@tanstack/react-query"

import { DateCutoffField, QualityField } from "@/components/channel-fields"
import { Clock } from "@/components/clock"
import { SettingsForm } from "@/components/settings-form"
import { Badge } from "@/components/ui/badge"
import { Label } from "@/components/ui/label"
import { api, mutations, type Channel, type Membership } from "@/lib/api"
import { profileLabel } from "@/lib/profiles"
import { queryKeys } from "@/lib/query-keys"
import { storeChannel } from "@/pages/channel/stored"

// Read-only: polls check each cookie profile on their own.
function MembershipList({ memberships }: { memberships: Membership[] }) {
  const profiles = useQuery({ queryKey: queryKeys.cookieProfiles(), queryFn: api.cookieProfiles })
  return (
    <div className="flex flex-col gap-2">
      <Label>Members-only access</Label>
      <p className="text-xs text-muted-foreground">
        A members-only video downloads with a cookie profile whose membership is confirmed. A poll
        that lists a members-only video checks each profile, at most once a day.
      </p>
      {memberships.length === 0 ? (
        <p className="text-xs text-muted-foreground">No profile checked yet.</p>
      ) : (
        <ul className="flex flex-col gap-1 text-sm">
          {memberships.map((m) => (
            <li key={m.profile} className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 wrap-anywhere">{profileLabel(m.profile, profiles.data)}</span>
              <Badge variant={m.is_member ? "default" : "secondary"}>
                {m.is_member ? "member" : "not a member"}
              </Badge>
              <span className="text-xs text-muted-foreground">
                checked <Clock iso={m.checked_at} />
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

async function loadChannel(id: string): Promise<Channel> {
  const channel = (await api.channels()).find((c) => c.id === id)
  if (!channel) throw new Error("This channel is no longer stored.")
  return channel
}

export function SettingsSection({ channel }: { channel: Channel }) {
  const queryClient = useQueryClient()
  return (
    <SettingsForm
      data={channel}
      toForm={({ date_after, format }) => ({ date_after, format })}
      toBody={(form) => (form.format.trim() ? form : "Enter a yt-dlp format.")}
      load={() => loadChannel(channel.id)}
      save={(body) => mutations.updateChannel(channel.id, body)}
      store={(saved) => storeChannel(queryClient, saved)}
      queryKey={queryKeys.channels()}
    >
      {(form, change) => (
        <div className="flex max-w-xl flex-col gap-6 p-4">
          <DateCutoffField
            id="channel-date-after"
            value={form.date_after}
            onChange={(date_after) => change({ date_after })}
          />
          <QualityField
            id="channel-format"
            format={form.format}
            onChange={(format) => change({ format })}
          />
          <MembershipList memberships={channel.memberships} />
        </div>
      )}
    </SettingsForm>
  )
}
