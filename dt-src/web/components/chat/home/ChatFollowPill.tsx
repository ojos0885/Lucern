import { ArrowDown } from "lucide-react";
import { useChatStageCopy } from "@/hooks/useChatStageCopy";

export function ChatFollowPill({ isStreaming, onJumpToBottom }: {
  isStreaming: boolean;
  onJumpToBottom: () => void;
}) {
  const copy = useChatStageCopy();
  return (
        <div
          data-follow-pill-dock="true"
          className="flex shrink-0 justify-center px-4 py-1.5"
        >
          <button
            type="button"
            data-follow-pill="true"
            onClick={onJumpToBottom}
            className="inline-flex min-h-8 pointer-coarse:min-h-11 items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--popover)] px-3.5 py-1.5 text-[12px] font-medium text-[var(--popover-foreground)] shadow-[var(--dt-shadow-sm,0_4px_16px_rgba(0,0,0,0.12))] transition-transform hover:scale-[1.02] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            {isStreaming ? (
              <>
                <span className="size-2 shrink-0 rounded-full bg-[var(--primary)] animate-pulse motion-reduce:animate-none" aria-hidden="true" />
                <span>{copy("generating_follow")}</span>
              </>
            ) : (
              <>
                <ArrowDown size={13} aria-hidden="true" />
                <span>{copy("back_to_bottom")}</span>
              </>
            )}
          </button>
        </div>
  );
}
