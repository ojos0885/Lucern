"use client";

import { useTranslation } from "react-i18next";
import { normalizeLanguage } from "@/i18n/languages";
import { getLocale } from "@/lib/datetime";

export default function GlobalErrorBoundary({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const { t, i18n } = useTranslation();
  const lang = normalizeLanguage(
    i18n?.language || (typeof navigator !== "undefined" ? navigator.language : "zh"),
  );
  const titleText = t("Something went wrong loading this page");
  const bodyText = t(
    "Your study progress and local data remain safely stored on this device. Try reloading this page or returning home.",
  );
  const reloadText = t("Retry loading");
  const homeText = t("Return home");

  return (
    <html lang={getLocale(lang)}>
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          fontFamily:
            "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif",
          background: "#FBF8F1",
          color: "#1D1914",
          padding: "24px",
        }}
      >
        <div
          style={{
            maxWidth: "420px",
            width: "100%",
            background: "#FFFFFF",
            border: "1px solid rgba(120, 83, 35, 0.16)",
            borderRadius: "16px",
            padding: "24px",
            textAlign: "center",
          }}
        >
          <h1 style={{ fontSize: "16px", fontWeight: 600, margin: "0 0 8px" }}>
            {titleText}
          </h1>
          <p style={{ fontSize: "13px", color: "#6D645A", lineHeight: 1.6, margin: "0 0 16px" }}>
            {bodyText}
          </p>
          {error?.message ? (
            <p
              style={{
                fontSize: "11px",
                color: "#6D645A",
                background: "#F5EFE3",
                borderRadius: "8px",
                padding: "8px 10px",
                margin: "0 0 16px",
                wordBreak: "break-word",
              }}
            >
              {error.message}
            </p>
          ) : null}
          <div style={{ display: "flex", gap: "8px", justifyContent: "center" }}>
            <button
              type="button"
              onClick={() => reset()}
              style={{
                background: "#C9751D",
                color: "#FFFFFF",
                border: "none",
                borderRadius: "10px",
                padding: "8px 16px",
                fontSize: "13px",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              {reloadText}
            </button>
            <button
              type="button"
              onClick={() => {
                window.location.href = "/chat";
              }}
              style={{
                background: "#f8fafc",
                color: "#0f172a",
                border: "1px solid #cbd5e1",
                borderRadius: "10px",
                padding: "8px 16px",
                fontSize: "13px",
                cursor: "pointer",
              }}
            >
              {homeText}
            </button>
          </div>
        </div>
      </body>
    </html>
  );
}
