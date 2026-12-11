import { extractBase64FromDataUrl } from "@/lib/file-attachments";

export const VIDEO_FREEZE_FRAME_EVENT = "dt:video-freeze-frame";

export interface VideoFreezeFrameAttachment {
  id: number;
  filename: string;
  base64: string;
  mimeType: string;
  previewUrl: string;
  timeLabel: string;
}

export async function readImageFileAsFreezeFrame(
  file: Blob,
  timeLabel = "",
): Promise<VideoFreezeFrameAttachment | null> {
  if (!file || (file.type && !file.type.startsWith("image/"))) return null;
  if (file.size > 10 * 1024 * 1024) return null;
  const rawName = "name" in file && typeof (file as File).name === "string" && (file as File).name.trim()
    ? (file as File).name.trim()
    : `board-frame-${Date.now()}.png`;
  const dataUrl = await new Promise<string>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : "");
    reader.onerror = () => resolve("");
    reader.readAsDataURL(file);
  });
  if (!dataUrl) return null;
  const base64 = extractBase64FromDataUrl(dataUrl);
  if (!base64) return null;
  const mimeType = file.type || "image/png";
  return {
    id: Date.now(),
    filename: rawName,
    base64,
    mimeType,
    previewUrl: dataUrl,
    timeLabel: timeLabel || "board",
  };
}

export async function captureVideoFrame({
  videoEl,
  playerBoxEl,
  seconds,
  timeLabel,
  allowTabCapture = false,
}: {
  videoEl: HTMLVideoElement | null;
  playerBoxEl: HTMLElement | null;
  seconds: number;
  timeLabel: string;
  allowTabCapture?: boolean;
}): Promise<VideoFreezeFrameAttachment | null> {
  const safeSec = Math.max(0, Math.floor(seconds));
  const filename = `video-frame-${safeSec}s.jpg`;

  if (videoEl && videoEl.videoWidth > 0 && videoEl.videoHeight > 0) {
    try {
      const scale = videoEl.videoWidth > 1280 ? 1280 / videoEl.videoWidth : 1;
      const width = Math.max(1, Math.round(videoEl.videoWidth * scale));
      const height = Math.max(1, Math.round(videoEl.videoHeight * scale));
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext("2d");
      if (ctx) {
        ctx.drawImage(videoEl, 0, 0, width, height);
        const dataUrl = canvas.toDataURL("image/jpeg", 0.86);
        const base64 = extractBase64FromDataUrl(dataUrl);
        if (base64) {
          return {
            id: Date.now(),
            filename,
            base64,
            mimeType: "image/jpeg",
            previewUrl: dataUrl,
            timeLabel,
          };
        }
      }
    } catch {
      // Cross-origin or DRM-protected HTML5 stream: fall through to desktop or tab capture.
    }
  }

  if (
    playerBoxEl &&
    typeof window !== "undefined" &&
    window.learningBrowser?.command
  ) {
    try {
      const rect = playerBoxEl.getBoundingClientRect();
      if (rect.width >= 80 && rect.height >= 80) {
        const res = await window.learningBrowser.command("capture-player-frame", {
          x: rect.x,
          y: rect.y,
          width: rect.width,
          height: rect.height,
        });
        if (res?.ok && res.frame?.base64) {
          return {
            id: Date.now(),
            filename,
            base64: res.frame.base64,
            mimeType: res.frame.mimeType || "image/jpeg",
            previewUrl: res.frame.dataUrl,
            timeLabel,
          };
        }
      }
    } catch {
      // Non-desktop or untrusted route: fall through to optional Web tab capture.
    }
  }

  if (
    allowTabCapture &&
    playerBoxEl &&
    typeof window !== "undefined" &&
    typeof navigator !== "undefined" &&
    typeof navigator.mediaDevices?.getDisplayMedia === "function"
  ) {
    let stream: MediaStream | null = null;
    try {
      const constraints: MediaStreamConstraints & { preferCurrentTab?: boolean } = {
        video: { displaySurface: "browser" } as MediaTrackConstraints,
        audio: false,
        preferCurrentTab: true,
      };
      stream = await navigator.mediaDevices.getDisplayMedia(constraints);
      const track = stream.getVideoTracks()[0];
      if (track) {
        const captureVideo = document.createElement("video");
        captureVideo.srcObject = stream;
        captureVideo.muted = true;
        await captureVideo.play();
        const rect = playerBoxEl.getBoundingClientRect();
        const vw = captureVideo.videoWidth || window.innerWidth;
        const vh = captureVideo.videoHeight || window.innerHeight;
        const scaleX = window.innerWidth > 0 ? vw / window.innerWidth : 1;
        const scaleY = window.innerHeight > 0 ? vh / window.innerHeight : 1;
        const sx = Math.max(0, Math.round(rect.x * scaleX));
        const sy = Math.max(0, Math.round(rect.y * scaleY));
        const sw = Math.min(vw - sx, Math.max(1, Math.round(rect.width * scaleX)));
        const sh = Math.min(vh - sy, Math.max(1, Math.round(rect.height * scaleY)));
        const outScale = sw > 1280 ? 1280 / sw : 1;
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(sw * outScale));
        canvas.height = Math.max(1, Math.round(sh * outScale));
        const ctx = canvas.getContext("2d");
        if (ctx && sw >= 40 && sh >= 40) {
          ctx.drawImage(captureVideo, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
          const dataUrl = canvas.toDataURL("image/jpeg", 0.86);
          const base64 = extractBase64FromDataUrl(dataUrl);
          if (base64) {
            return {
              id: Date.now(),
              filename,
              base64,
              mimeType: "image/jpeg",
              previewUrl: dataUrl,
              timeLabel,
            };
          }
        }
      }
    } catch {
      // User dismissed tab capture prompt or browser blocked it: caller falls back to Ctrl+V paste.
    } finally {
      stream?.getTracks().forEach((t) => t.stop());
    }
  }

  return null;
}
