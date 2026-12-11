export default function ReadingLoading() {
  return (
    <div
      role="status"
      aria-busy="true"
      className="flex h-full min-h-0 flex-1 gap-4 bg-[var(--background)] p-6"
    >
      <div className="min-w-0 flex-1 space-y-3">
        <div className="h-5 w-48 animate-pulse rounded-md bg-[var(--muted)]" />
        <div className="h-[68%] w-full animate-pulse rounded-xl bg-[var(--muted)]" />
      </div>
      <div className="hidden w-80 shrink-0 space-y-2.5 lg:block">
        <div className="h-4 w-2/3 animate-pulse rounded-md bg-[var(--muted)]" />
        <div className="h-3 w-full animate-pulse rounded-md bg-[var(--muted)]" />
        <div className="h-3 w-5/6 animate-pulse rounded-md bg-[var(--muted)]" />
        <div className="h-3 w-4/5 animate-pulse rounded-md bg-[var(--muted)]" />
      </div>
    </div>
  );
}
