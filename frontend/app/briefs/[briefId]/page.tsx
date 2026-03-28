import { BriefWorkspace } from "@/modules/briefs/brief-workspace";

export default async function BriefPage({
  params,
}: {
  params: Promise<{ briefId: string }>;
}) {
  const { briefId } = await params;
  // briefId is treated as narrativeId — briefs are keyed per narrative
  return <BriefWorkspace narrativeId={briefId} />;
}
