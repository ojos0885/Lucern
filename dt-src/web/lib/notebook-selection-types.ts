// Shared types used by Notebook reference pickers.

export interface Notebook {
  id: string;
  name: string;
  description: string;
  record_count: number;
  color: string;
}

export interface NotebookRecord {
  id: string;
  title: string;
  summary?: string;
  user_query: string;
  output: string;
  type: string;
}

export interface SelectedRecord extends NotebookRecord {
  notebookId: string;
  notebookName: string;
}

export function getTypeColor(type: string): string {
  switch (type) {
    case "solve":
      return "bg-info-surface text-info-foreground border-info/30";
    case "question":
      return "bg-[var(--accent)] text-[var(--accent-foreground)] border-[var(--border)]";
    case "research":
      return "bg-success-surface text-success-foreground border-success/30";
    case "chat":
      return "bg-info-surface text-info-foreground border-info/30";
    case "co_writer":
      return "bg-warning-surface text-warning-foreground border-warning/30";
    default:
      return "bg-muted text-foreground border-border";
  }
}
