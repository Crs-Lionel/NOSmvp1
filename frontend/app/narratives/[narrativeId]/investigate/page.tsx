import { NarrativeInvestigationWorkspace } from "@/modules/narratives/narrative-workspaces";

export default async function NarrativeInvestigatePage({
  params
}: {
  params: Promise<{ narrativeId: string }>;
}) {
  const { narrativeId } = await params;
  return <NarrativeInvestigationWorkspace narrativeId={narrativeId} />;
}
