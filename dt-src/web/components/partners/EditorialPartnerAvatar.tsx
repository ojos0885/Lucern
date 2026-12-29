'use client'

import { useState } from 'react'
import type { AvatarVariant, PartnerMood } from '@/lib/feedback-experience'
import { partnerMoodAvatarAsset } from '@/lib/gamification-assets'

const PALETTES: Record<AvatarVariant, { bg: string; ink: string; accent: string }> = {
  linyu: { bg: '#e9eff5', ink: '#1e293b', accent: '#3d6b8a' },
  suhe: { bg: '#eaf2ec', ink: '#1f2d24', accent: '#4f7a5b' },
  vesper: { bg: '#efeaf6', ink: '#292238', accent: '#6d5a8c' },
  aqi: { bg: '#f7ece6', ink: '#361f14', accent: '#b0501e' },
  artifact: { bg: '#f4efe3', ink: '#3a2e1a', accent: '#8c6a2f' },
  classic: { bg: '#efeaf6', ink: '#292238', accent: '#6d5a8c' },
}

export function EditorialPartnerAvatar({
  variant = 'linyu',
  mood = 'idle',
  size = 44,
  className = '',
}: {
  variant?: AvatarVariant
  mood?: PartnerMood
  size?: number
  className?: string
}) {
  const p = PALETTES[variant] ?? PALETTES.classic
  const isDelight = mood === 'delight'
  const isAlert = mood === 'alert'
  const isSigh = mood === 'sigh'
  const artSrc = partnerMoodAvatarAsset(variant, mood)?.trim()
  const [failedSrc, setFailedSrc] = useState<string | null>(null)

  if (artSrc && failedSrc !== artSrc) {
    return (
      <span
        data-variant={variant}
        data-mood={mood}
        aria-hidden="true"
        className={`inline-flex shrink-0 overflow-hidden rounded-full border border-border/70 ${className}`}
        style={{ width: size, height: size, backgroundColor: p.bg }}
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={artSrc}
          alt=""
          width={size}
          height={size}
          loading="lazy"
          decoding="async"
          draggable={false}
          onError={() => setFailedSrc(artSrc)}
          className="h-full w-full select-none object-cover"
        />
      </span>
    )
  }

  return (
    <span
      data-variant={variant}
      data-mood={mood}
      aria-hidden="true"
      className={`inline-flex shrink-0 items-center justify-center rounded-full border border-border/70 ${className}`}
      style={{ width: size, height: size, backgroundColor: p.bg }}
    >
      <svg
        viewBox="0 0 48 48"
        width={size - 4}
        height={size - 4}
        fill="none"
        stroke={p.ink}
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {variant === 'artifact' ? (
          <>
            {/* Celadon paperweight silhouette with ink shimmer */}
            <path d="M12 32c0-8 5-16 12-16s12 8 12 16H12z" fill={p.accent} fillOpacity="0.18" />
            <circle cx="24" cy="14" r="2.2" fill={isDelight ? p.accent : 'none'} />
            {isDelight && (
              <>
                <path d="M14 14l2 2" stroke={p.accent} />
                <path d="M34 14l-2 2" stroke={p.accent} />
              </>
            )}
            {isAlert ? (
              <path d="M19 25l2 2 4-4 4 4 2-2" stroke={p.accent} />
            ) : (
              <path d={isSigh ? 'M19 27c2 1.5 8 1.5 10 0' : 'M18 25c2.5-1.5 9.5-1.5 12 0'} stroke={p.accent} />
            )}
          </>
        ) : (
          <>
            {/* Editorial ink portrait head & collar */}
            <circle cx="24" cy="21" r="9.5" fill="#ffffff" fillOpacity="0.72" />
            {variant === 'linyu' ? (
              /* Crisp swept hair + glasses cue */
              <>
                <path d="M15 19c1-6 6-9 10-9 5 0 8 3 9 9" />
                <rect x="17" y="19" width="5.5" height="4" rx="1.2" stroke={p.accent} />
                <rect x="25.5" y="19" width="5.5" height="4" rx="1.2" stroke={p.accent} />
                <path d="M22.5 21h3" stroke={p.accent} />
              </>
            ) : variant === 'vesper' ? (
              /* Alchemist prism hood & sparkle constellation */
              <>
                <path d="M13 24c0-9 5-14 11-14s11 5 11 14" />
                <polygon points="24,10 26.5,14 24,16 21.5,14" stroke={p.accent} />
              </>
            ) : variant === 'aqi' ? (
              /* Spiky silhouette + angled eyebrow swagger */
              <>
                <path d="M14 19l4-8 6 3 6-4 4 9" />
                <path d="M18.5 18l3.5 1.2" stroke={p.accent} />
                <path d="M29.5 18l-3.5 1.2" stroke={p.accent} />
              </>
            ) : (
              /* Gentle curved hair + leaf hairpin cue */
              <>
                <path d="M14.5 21c0-6.5 4.2-11 9.5-11s9.5 4.5 9.5 11" />
                <path d="M31 13c2 0 3.5 1.2 4 3" stroke={p.accent} />
              </>
            )}
            {/* Eyes / brows reacting to 4 moods */}
            {variant !== 'linyu' && (
              <>
                {isDelight ? (
                  <>
                    <path d="M19 21c1-1.3 2-1.3 3 0" />
                    <path d="M26 21c1-1.3 2-1.3 3 0" />
                  </>
                ) : isSigh ? (
                  <>
                    <path d="M18.5 20.5h3.5" />
                    <path d="M26 20.5h3.5" />
                  </>
                ) : (
                  <>
                    <circle cx="20.5" cy="21" r="1" fill={p.ink} />
                    <circle cx="27.5" cy="21" r="1" fill={p.ink} />
                  </>
                )}
              </>
            )}
            {/* Mouth expression */}
            {isDelight ? (
              <path d="M21 25.5c1.8 1.8 4.2 1.8 6 0" stroke={p.accent} />
            ) : isAlert ? (
              <circle cx="24" cy="26" r="1.2" stroke={p.accent} />
            ) : isSigh ? (
              <path d="M21.5 26.5c1.5-1 3.5-1 5 0" />
            ) : (
              <path d="M21.5 25.8h5" />
            )}
            {/* Minimal collar stroke */}
            <path d="M14 39c1.5-5 5.5-7.5 10-7.5s8.5 2.5 10 7.5" fill={p.accent} fillOpacity="0.16" />
          </>
        )}
      </svg>
    </span>
  )
}
