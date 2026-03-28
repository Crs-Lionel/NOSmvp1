import { MeasureWorkspace } from "@/modules/narratives/measure-workspace";

export default async function NarrativeMeasurePage({
  params,
}: {
  params: Promise<{ narrativeId: string }>;
}) {
  const { narrativeId } = await params;
  return <MeasureWorkspace narrativeId={narrativeId} />;
}
