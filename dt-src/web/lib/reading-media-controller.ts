import {
  html5PlayerController,
  youtubePlayerController,
  type PlayerController,
  type YouTubePlayerLike,
} from "@/lib/video-player-controller";

export interface ReadingMediaController extends PlayerController {
  /** Whether playback reports its current time to the reading workspace. */
  tracksPosition: boolean;
}

export type { YouTubePlayerLike };

function withPositionTracking(
  controller: PlayerController,
): ReadingMediaController {
  return { ...controller, tracksPosition: true };
}

export function youtubeReadingController(
  player: YouTubePlayerLike,
): ReadingMediaController {
  return withPositionTracking(youtubePlayerController(player));
}

export function html5ReadingController(
  media: HTMLMediaElement,
): ReadingMediaController {
  return withPositionTracking(html5PlayerController(media));
}
