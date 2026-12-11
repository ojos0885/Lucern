import { CoWriterArchiveShell } from "../archive-shell";

export default async function CoWriterDocArchivePage({
  params,
}: {
  params: Promise<{ docId?: string }>;
}) {
  const resolved = await params;
  return <CoWriterArchiveShell docId={resolved?.docId} />;
}
