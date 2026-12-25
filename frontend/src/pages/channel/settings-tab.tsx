import { PageSection } from "@/components/query-state"
import { UnmountedByContext } from "@/hooks/use-unsaved-changes"
import { type Channel, type Source } from "@/lib/api"
import { ArchiveSection } from "@/pages/channel/archive-section"
import { SettingsSection } from "@/pages/channel/settings-section"
import { WordsSection } from "@/pages/channel/words-section"

const UNMOUNTED_BY = ["tab"]

// What to archive, the title words, and the download settings with the membership list.
export function SettingsTab({ channel, sources }: { channel: Channel; sources: Source[] }) {
  return (
    <UnmountedByContext value={UNMOUNTED_BY}>
      <div className="flex flex-col gap-6">
        <PageSection title="What to archive">
          <ArchiveSection channel={channel} sources={sources} />
        </PageSection>
        <PageSection title="Title words">
          <WordsSection channel={channel} sources={sources} />
        </PageSection>
        <PageSection title="Download settings">
          <SettingsSection channel={channel} />
        </PageSection>
      </div>
    </UnmountedByContext>
  )
}
