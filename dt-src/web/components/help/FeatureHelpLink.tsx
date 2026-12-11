"use client";
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { CircleHelp } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { helpHref } from '@/lib/feature-help-routes';
interface HelpLinkProps { menu?:boolean; compact?:boolean; onNavigate?:()=>void; path?:string }
export default function FeatureHelpLink(props: HelpLinkProps) {
  return props.path ? <HelpLinkBody {...props} pathname={props.path} /> : <ContextHelpLink {...props} />;
}
function ContextHelpLink(props: HelpLinkProps) {
  const pathname=usePathname() ?? '/chat';
  return <HelpLinkBody {...props} pathname={pathname} />;
}
function HelpLinkBody({menu=false,compact=false,onNavigate,pathname}: HelpLinkProps & {pathname:string}) {
  const {t}=useTranslation();
  if (pathname.startsWith('/help')) return null;
  return <Link href={helpHref(pathname)} prefetch={false} onClick={onNavigate} role={menu?'menuitem':undefined}
    className={menu?'dt-menu-item':compact?'dt-studio-header-btn':'inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-lg px-2 py-1.5 text-[12.5px] text-[var(--primary)] hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]'}>
    <CircleHelp size={compact?15:16} strokeWidth={1.7} aria-hidden="true" /><span className={compact?'hidden xl:inline':undefined}>{t('How to use')}</span>
  </Link>;
}
