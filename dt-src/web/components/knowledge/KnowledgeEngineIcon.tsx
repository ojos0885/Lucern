import { BookOpen, BookText, FolderGit2, Globe, Library } from "lucide-react";
import { SUBJECT_META, type MaterialSubject } from "@/lib/material-subjects";

export function knowledgeSourceIconId(input: {
  provider?: string | null;
  type?: string | null;
}): string {
  if (input.type === "obsidian") return "obsidian";
  if (input.type === "marginnote4") return "marginnote4";
  if (input.type === "kiwix") return "kiwix";
  return input.provider || "native";
}

export default function KnowledgeEngineIcon({
  engine,
  subject,
  showSubjectDot = false,
  size = 20,
  className = "",
}: {
  engine?: string | null;
  subject?: MaterialSubject;
  showSubjectDot?: boolean;
  size?: number;
  className?: string;
}) {
  const iconSize = Math.max(14, Math.round(size * 0.56));
  const boxStyle = { width: size, height: size };

  let Icon = BookOpen;
  let toneClass = subject
    ? SUBJECT_META[subject].iconBoxClass
    : "bg-[var(--accent)] text-[var(--primary)]";

  if (engine === "obsidian" || engine === "marginnote4") {
    Icon = FolderGit2;
    toneClass = "bg-[var(--info-surface)] text-[var(--info)]";
  } else if (engine === "kiwix") {
    Icon = Globe;
    toneClass = "bg-[var(--success-surface)] text-[var(--success)]";
  } else if (engine === "pageindex" || engine === "pageindex-oss") {
    Icon = BookText;
    if (!subject) toneClass = "bg-[var(--warning-surface)] text-[var(--warning)]";
  } else if (
    engine === "lightrag" ||
    engine === "lightrag-server" ||
    engine === "graphrag" ||
    engine === "ima"
  ) {
    Icon = Library;
    if (!subject) toneClass = "bg-[var(--secondary)] text-[var(--secondary-foreground)]";
  }

  return (
    <span
      aria-hidden="true"
      style={boxStyle}
      className={`relative inline-flex shrink-0 items-center justify-center rounded-lg ${toneClass} ${className}`.trim()}
    >
      <Icon size={iconSize} strokeWidth={1.75} />
      {showSubjectDot && subject && (
        <span
          className={`absolute -right-0.5 -top-0.5 h-1.5 w-1.5 rounded-full ring-2 ring-[var(--card)] ${SUBJECT_META[subject].dotClass}`}
        />
      )}
    </span>
  );
}
