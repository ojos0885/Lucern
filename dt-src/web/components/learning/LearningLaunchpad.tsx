'use client';
import Link from '@/components/common/IntentLink';
import { ArrowUpRight, Library, PlayCircle } from 'lucide-react';
import { useTranslation } from "react-i18next";
import { useAuthStatus } from '@/hooks/useAuthStatus';
import { useModules } from '@/hooks/useModules';
import { scopedUrl } from '@/lib/workspace-scope';
import styles from './LearningLaunchpad.module.css';

// Additional exam modules join this list when their routes are actually available.
const groups = [
  { title: 'Learn and organize', description: 'Study a lesson, then keep what you learned.', entries: [
    { href: '/learning/reading/materials?view=video&video=1', module: '/learning/reading', title: 'Video learning', detail: 'Watch a YouTube lesson, ask about its subtitles and save notes.', icon: PlayCircle },
    { href: '/notebooks?tab=cheatsheets', module: '/learning/outcomes', title: 'outputs.title', detail: 'Find your saved explanations, notes and review summaries.', icon: Library },
  ] },
] as const;

export default function LearningLaunchpad() {
  const { t: entryText } = useTranslation();
  const { learningPolicy } = useAuthStatus();
  const modules = useModules();
  if (learningPolicy && !learningPolicy.allowedSurfaces.includes('chat')) return null;
  return <div className={styles.root} data-learning-launchpad>
    {groups.map(group => {
      const entries = group.entries.filter(entry => modules.available(entry.module));
      if (!entries.length) return null;
      return <section key={group.title} className={styles.section} aria-label={entryText(group.title)}>
        <h2>{entryText(group.title)}</h2><p className={styles.description}>{entryText(group.description)}</p>
        <div className={styles.entries}>{entries.map(entry => <Link key={entry.href} href={scopedUrl(entry.href)} prefetch={false} className={styles.entry}>
          <entry.icon size={20} strokeWidth={1.7} className={styles.icon} aria-hidden="true" />
          <span className={styles.copy}><span className={styles.title}>{entryText(entry.title)}</span><span className={styles.detail}>{entryText(entry.detail)}</span></span>
          <ArrowUpRight size={17} className={styles.arrow} aria-hidden="true" />
        </Link>)}</div>
      </section>;
    })}
  </div>;
}
