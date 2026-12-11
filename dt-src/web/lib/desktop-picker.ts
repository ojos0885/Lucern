export interface DesktopFileFilter {
  name: string;
  extensions: string[];
}

interface DesktopPickerBridge {
  backup?: (action: "export" | "restore", ticket: string, profile?: string) => Promise<unknown>;
  pickDirectory?: (title?: string) => Promise<string | null>;
  pickFile?: (options?: {
    title?: string;
    filters?: DesktopFileFilter[];
  }) => Promise<string | null>;
}

function desktopBridge(): DesktopPickerBridge | undefined {
  if (typeof window === "undefined") return undefined;
  return (window as Window & { desktop?: DesktopPickerBridge }).desktop;
}

export function hasDesktopDirectoryPicker(): boolean {
  return typeof desktopBridge()?.pickDirectory === "function";
}

export function hasDesktopFilePicker(): boolean {
  return typeof desktopBridge()?.pickFile === "function";
}

export async function pickDesktopDirectory(title?: string): Promise<string | null> {
  const fn = desktopBridge()?.pickDirectory;
  if (typeof fn !== "function") return null;
  const picked = await fn(title);
  return typeof picked === "string" && picked.trim() ? picked.trim() : null;
}

export async function pickDesktopFile(options?: {
  title?: string;
  filters?: DesktopFileFilter[];
}): Promise<string | null> {
  const fn = desktopBridge()?.pickFile;
  if (typeof fn !== "function") return null;
  const picked = await fn(options);
  return typeof picked === "string" && picked.trim() ? picked.trim() : null;
}


export function desktopBackup() {
  return desktopBridge()?.backup;
}
