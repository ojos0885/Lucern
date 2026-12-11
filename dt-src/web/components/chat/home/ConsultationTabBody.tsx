import type { StreamEvent } from "@/features/chat/model/protocol";
import SubagentRunTranscript from "./SubagentRunTranscript";

export default function ConsultationTabBody({ tabEvents }: { tabEvents: StreamEvent[] }) {
  return <SubagentRunTranscript events={tabEvents} className="min-h-full" />;
}
