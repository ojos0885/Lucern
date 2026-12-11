'use client';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useRef, type ComponentProps } from 'react';

/** Warm only the destination the learner points to, not every home-page route. */
export default function IntentLink(props: ComponentProps<typeof Link>) {
  const router = useRouter();
  const warmed = useRef<string | null>(null);
  const warm = () => {
    if (typeof props.href !== 'string' || !props.href.startsWith('/') || warmed.current === props.href) return;
    warmed.current = props.href;
    router.prefetch(props.href);
  };
  return <Link {...props} prefetch={false}
    onMouseEnter={event => { props.onMouseEnter?.(event); if (!event.defaultPrevented) warm(); }}
    onFocus={event => { props.onFocus?.(event); if (!event.defaultPrevented) warm(); }}
    onTouchStart={event => { props.onTouchStart?.(event); if (!event.defaultPrevented) warm(); }} />;
}
