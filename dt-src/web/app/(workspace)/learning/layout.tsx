export default function LearningLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <div data-learning-layout="" className="flex h-full min-h-0 flex-col bg-[var(--background)]">{children}</div>
}
