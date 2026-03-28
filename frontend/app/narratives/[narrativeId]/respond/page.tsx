import { RespondWorkspace } from "@/modules/narratives/respond-workspace";

export default async function NarrativeRespondPage({
  params,
}: {
  params: Promise<{ narrativeId: string }>;
}) {
  const { narrativeId } = await params;
  return <RespondWorkspace narrativeId={narrativeId} />;
}
