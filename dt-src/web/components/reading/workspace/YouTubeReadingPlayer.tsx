"use client";

import { useEffect, useRef } from "react";

import {
  youtubeReadingController,
  type ReadingMediaController,
} from "@/lib/reading-media-controller";
import { loadYouTubeApi } from "@/lib/youtube-iframe-api";

export function YouTubeReadingPlayer({
  videoId,
  startSeconds,
  positionReady = true,
  onController,
  onTime,
  onPersist,
  onError,
}: {
  videoId: string;
  startSeconds: number;
  positionReady?: boolean;
  onController(controller: ReadingMediaController | null): void;
  onTime(seconds: number, duration: number): void;
  onPersist(): void;
  onError(error: number | string): void;
}) {
  const playerRootRef = useRef<HTMLDivElement>(null);
  const initial = useRef(startSeconds);
  useEffect(() => { initial.current = startSeconds; }, [startSeconds]);

  // Host callbacks change when the selected cue changes; that must not recreate the iframe.
  const callbacks = useRef({onController, onTime, onPersist, onError});
  useEffect(() => { callbacks.current = {onController, onTime, onPersist, onError}; },
    [onController, onTime, onPersist, onError]);

  useEffect(() => {
    const root = playerRootRef.current;
    if (!root || !positionReady) return;
    const mount = document.createElement("div");
    mount.style.width = "100%";
    mount.style.height = "100%";
    root.replaceChildren(mount);
    let cancelled = false;
    let controller: ReadingMediaController | null = null;
    let timer = 0;
    let played = false;
    let player: InstanceType<NonNullable<typeof window.YT>["Player"]> | undefined;
    void loadYouTubeApi()
      .then((YT) => {
        if (cancelled) return;
        player = new YT.Player(mount, {
          videoId,
          host: "https://www.youtube-nocookie.com",
          width: "100%",
          height: "100%",
          playerVars: {
            origin: window.location.origin,
            playsinline: 1,
            rel: 0,
            start: Math.max(0, Math.floor(initial.current)),
          },
          events: {
            onReady: (event) => {
              if (cancelled) return;
              controller = youtubeReadingController(event.target);
              callbacks.current.onController(controller);
              timer = window.setInterval(
                () => played &&
                  callbacks.current.onTime(
                    controller?.currentTime() || 0,
                    controller?.duration() || 0,
                  ),
                250,
              );
            },
            onStateChange: (event) => {
              if (cancelled) return;
              if (event.data === 1) played = true;
              if (played && (event.data === 0 || event.data === 2)) {
                callbacks.current.onPersist();
              }
            },
            onError: (event) => {
              if (!cancelled) callbacks.current.onError(event.data);
            },
          },
        });
      })
      .catch((caught) => {
        if (!cancelled) {
          callbacks.current.onError(
            caught instanceof Error
              ? caught.message
              : "YouTube playback failed.",
          );
        }
      });
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      callbacks.current.onController(null);
      player?.destroy();
      root.replaceChildren();
    };
  }, [videoId, positionReady]);

  return <div ref={playerRootRef} className="h-full w-full bg-black" />;
}
