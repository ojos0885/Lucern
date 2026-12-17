'use client';
import { useState } from 'react';
import dynamic from 'next/dynamic';
import { useRouter, useSearchParams } from 'next/navigation';
import { PlayCircle, Plus } from 'lucide-react';
import Link from 'next/link';
import { useVideoLearningText } from '@/hooks/useVideoLearningText';
import { useTranslation } from "react-i18next";
import { readingCollectionRoute, WATCHING_HOME } from '@/lib/learning-routes';
import { useDesktopLearningBrowser } from "@/hooks/useDesktopLearningBrowser";
import QuietLoading from '@/components/common/QuietLoading';
const AddVideo = dynamic(() => import('./AddMaterialsDialog').then(module => module.AddMaterialsDialog), { loading: () => <QuietLoading /> });

export default function VideoLearningEntry() {
  const videoText = useVideoLearningText();
  const { t: entryText } = useTranslation();
  const router = useRouter();
  const params = useSearchParams();
  const [opened, setOpened] = useState(false);
  const desktopBrowserCapable = useDesktopLearningBrowser();
  const requested = params.get('video') === '1';
  const close = () => {
    setOpened(false);
    if (requested) {
      const next = new URLSearchParams(params.toString());
      next.delete('video');
      const qs = next.toString();
      router.replace(`/learning/reading${qs ? `?${qs}` : ''}`, { scroll: false });
    }
  };
  return (
    <section
      data-video-learning
      className="mb-4 rounded-xl border border-[var(--border)] bg-secondary/35 px-3.5 py-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1">
          <Link
            href={WATCHING_HOME}
            className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[var(--foreground)] hover:text-[var(--primary)]"
          >
            <PlayCircle size={16} aria-hidden="true" className="text-[var(--primary)]" />
            {entryText('Video learning')}
          </Link>
          <span className="text-xs text-[var(--muted-foreground)]">
            {entryText('videoEntry.multiSiteSubtitle')}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {desktopBrowserCapable && (
            <Link
              href="/learning/reading/materials?view=video&tab=browser"
              className="inline-flex h-8 items-center rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium hover:bg-[var(--muted)]"
            >
              {videoText('browser_title')}
            </Link>
          )}
          <button
            type="button"
            onClick={() => setOpened(true)}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-2.5 text-xs font-medium text-[var(--primary-foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <Plus size={14} aria-hidden="true" />
            {entryText('Add video')}
          </button>
        </div>
      </div>
      <details className="mt-1.5 text-xs leading-6">
        <summary className="w-fit cursor-pointer rounded-md py-1 text-[var(--muted-foreground)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]">
          {entryText('How video learning works')}
        </summary>
        <ol className="mt-1 max-w-3xl list-decimal space-y-1.5 pl-5 text-[var(--foreground)]">
          <li>{entryText('videoEntry.multiSiteStep1')}</li>
          <li>{entryText('Add the video and open its collection. Available subtitles or chapter labels appear beside the player.')}</li>
          <li>{entryText('Select a subtitle passage to ask for an explanation. Use timestamps to revisit the source and save useful notes.')}</li>
        </ol>
        <p className="mt-2 max-w-3xl text-[var(--muted-foreground)]">
          {entryText('If captions are unavailable, import an SRT or VTT file or transcribe the video locally when audio is available.')}
        </p>
        <p className="mt-1 max-w-3xl text-[var(--muted-foreground)]">
          {entryText('AI explanations and articles use your configured model and appear on your learning bill.')}
        </p>
      </details>
      {(opened || requested) && (
        <AddVideo
          mode="create"
          videoOnly
          onClose={close}
          onDone={({ workspace, videoRoute }) => {
            setOpened(false);
            if (videoRoute) router.push(videoRoute);
            else if (workspace) router.push(readingCollectionRoute(workspace.workspace_id));
            else close();
          }}
        />
      )}
    </section>
  );
}
