"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";
import { SettingsPageHeader, subPanelClass } from "@/components/settings/shared";

const sections = [
  { href: "/settings/voice", en: "Speech synthesis and transcription", zh: "语音合成与转写" },
  { href: "/settings/multimodal", en: "Image and video models", zh: "图像与视频模型" },
  { href: "/settings/search", en: "Web search providers", zh: "网络搜索提供方" },
  { href: "/settings/video-learning", en: "Video learning", zh: "视频学习" },
];
export default function MediaSearchSettingsSection() {
  const { t } = useTranslation();
  return (
    <div className="space-y-5">
      <SettingsPageHeader title={t("Media and search")} />
      <nav className={subPanelClass + " divide-y divide-border"}>
        {sections.map((section) => (
          <Link
            href={section.href}
            key={section.href}
            className="block p-4 text-sm hover:underline focus-visible:underline"
          >
            {t(section.en)}
          </Link>
        ))}
      </nav>
    </div>
  );
}
