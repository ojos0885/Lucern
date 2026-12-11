"use client";

import { useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  getActiveBackgroundTasks,
  getServerActiveBackgroundTasks,
  subscribeBackgroundTasks,
} from "@/lib/background-tasks";
import { navigateTask } from "@/lib/workspace-scope";
import { AnchoredMenu } from "@/shared/ui/AnchoredMenu";

export function ReadingBackgroundTasksCapsule() {
  const { t } = useTranslation();
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);

  const tasks = useSyncExternalStore(
    subscribeBackgroundTasks,
    getActiveBackgroundTasks,
    getServerActiveBackgroundTasks,
  );

  if (tasks.length === 0) return null;

  const pillClass =
    "inline-flex h-7 shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)] [@media(pointer:coarse)]:min-h-[44px]";

  if (tasks.length === 1) {
    const primary = tasks[0];
    return (
      <Link
        href={primary.href}
        prefetch={false}
        role="status"
        data-testid="reading-background-tasks-capsule"
        aria-label={t("studio.backgroundTasksCapsule", {
          count: 1,
          defaultValue: "{{count}} task running",
        })}
        onClick={(event) => {
          if (
            event.metaKey ||
            event.ctrlKey ||
            event.shiftKey ||
            event.button === 1
          ) {
            return;
          }
          event.preventDefault();
          navigateTask(primary.href, router.push);
        }}
        className={pillClass}
      >
        <span
          aria-hidden="true"
          className="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--primary)]"
        />
        <span className="max-w-[112px] truncate tabular-nums sm:max-w-[180px]">
          {primary.label ||
            t("studio.backgroundTasksCapsule", {
              count: 1,
              defaultValue: "{{count}} task running",
            })}
        </span>
      </Link>
    );
  }

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        role="status"
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        data-testid="reading-background-tasks-capsule"
        aria-label={t("studio.backgroundTasksMenuLabel", {
          defaultValue: "Running background tasks",
        })}
        onClick={() => setMenuOpen((prev) => !prev)}
        className={pillClass}
      >
        <span
          aria-hidden="true"
          className="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--primary)]"
        />
        <span className="max-w-[112px] truncate tabular-nums sm:max-w-[180px]">
          {t("studio.backgroundTasksCapsule", {
            count: tasks.length,
            defaultValue: "{{count}} tasks running",
          })}
        </span>
        <ChevronDown size={12} aria-hidden="true" className="shrink-0 opacity-75" />
      </button>
      {menuOpen && (
        <AnchoredMenu
          anchor={triggerRef}
          setOpen={setMenuOpen}
          label={t("studio.backgroundTasksMenuLabel", {
            defaultValue: "Running background tasks",
          })}
          testId="reading-background-tasks-menu"
          side="bottom"
          align="end"
          className="w-64 gap-0.5 p-1.5"
        >
          {tasks.map((task) => (
            <button
              key={task.id}
              type="button"
              role="menuitem"
              onClick={() => {
                setMenuOpen(false);
                navigateTask(task.href, router.push);
              }}
              className="dt-menu-item"
            >
              <span
                aria-hidden="true"
                className="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--primary)]"
              />
              <span className="min-w-0 flex-1 truncate">{task.label}</span>
            </button>
          ))}
        </AnchoredMenu>
      )}
    </>
  );
}
