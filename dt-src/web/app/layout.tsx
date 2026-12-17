import type { Metadata, Viewport } from "next";
import { Geist, Lora, Noto_Sans_SC, Noto_Serif_SC } from "next/font/google";
import "./globals.css";
import "@/features/ui-layout/classic/classic.css";
import "./workspace-surfaces.css";
import ThemeScript from "@/components/ThemeScript";
import ToastViewport from "@/components/common/ToastViewportLazy";
import FeynmanHostLazy from "@/features/feynman/FeynmanHostLazy";
import CustomLectureHostLazy from "@/features/whiteboard/components/CustomLectureHostLazy";
import BillingBudgetNotifier from "@/components/common/BillingBudgetNotifierLazy";
import DesktopUpdateNotifier from "@/components/common/DesktopUpdateNotifierLazy";
import RootEffectsLazy from "@/components/common/RootEffectsLazy";
import MotionProvider from "@/components/common/MotionProvider";
import { WorkspaceNavigation } from "@/components/workspaces/WorkspaceNavigation";
import { AppShellProvider } from "@/context/AppShellContext";
import { I18nClientBridge } from "@/i18n/I18nClientBridge";

// Geist matches the public site (deeptutor.info) and stays crisp at the
// small UI sizes the composer/toolbars use, unlike the rounder Jakarta.
const fontSans = Geist({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-sans",
});

const fontSerif = Lora({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-serif",
});

const fontSansSc = Noto_Sans_SC({
  weight: ["400", "500", "600", "700"],
  display: "swap",
  preload: false,
  variable: "--font-sans-sc",
});

const fontSerifSc = Noto_Serif_SC({
  weight: ["400", "500", "600", "700"],
  display: "swap",
  preload: false,
  variable: "--font-serif-sc",
});

export const viewport: Viewport = { interactiveWidget: "resizes-content" };

export const metadata: Metadata = {
  title: "Lucern · 澄灯",
  description: "A quiet light for deep minds — local-first scholarly reading, spaced-repetition memory & cited writing studio",
  manifest: "/manifest.webmanifest",
  appleWebApp: {
    capable: true,
    statusBarStyle: "default",
    title: "Lucern",
  },
  other: { google: "notranslate" },
  icons: {
    icon: [
      { url: "/brand/lucern-mark.svg", type: "image/svg+xml" },
      { url: "/brand/favicon-16x16.png", sizes: "16x16", type: "image/png" },
      { url: "/brand/favicon-32x32.png", sizes: "32x32", type: "image/png" },
    ],
    apple: "/brand/apple-touch-icon.png",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="zh-CN"
      translate="no"
      suppressHydrationWarning
      data-scroll-behavior="smooth"
      className={`notranslate ${fontSans.variable} ${fontSerif.variable} ${fontSansSc.variable} ${fontSerifSc.variable}`}
    >
      <head>
        <ThemeScript />
      </head>
      <body
        className="font-sans bg-[var(--background)] text-[var(--foreground)]"
        suppressHydrationWarning
      >
        <RootEffectsLazy />
        <AppShellProvider>
          <WorkspaceNavigation />
          <MotionProvider>
            <I18nClientBridge>{children}</I18nClientBridge>
            <ToastViewport />
            <FeynmanHostLazy />
            <CustomLectureHostLazy />
            <BillingBudgetNotifier />
            <DesktopUpdateNotifier />
          </MotionProvider>
        </AppShellProvider>
      </body>
    </html>
  );
}
