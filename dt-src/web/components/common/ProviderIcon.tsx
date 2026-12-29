import { IconImage } from "@/components/common/IconImage";
import { Bot } from "lucide-react";
import { providerIconSpec } from "@/lib/provider-branding";

/** Locally bundled provider marks; no third-party request is needed to render them. */
export default function ProviderIcon({
  provider,
  size = 13,
  className = "",
}: {
  provider?: string | null;
  size?: number;
  className?: string;
}) {
  const spec = providerIconSpec(provider);
  const file = spec?.file.trim();
  const darkFile = spec?.darkFile?.trim();
  if (!file) {
    return <Bot size={size} strokeWidth={1.7} aria-hidden className={`shrink-0 ${className}`.trim()} />;
  }
  return (
    <span
      aria-hidden
      className={`inline-flex shrink-0 items-center justify-center ${className}`.trim()}
      style={{ width: size, height: size }}
    >
      <IconImage
        src={`/provider-icons/${file}`}
        fallback={<Bot size={size} strokeWidth={1.7} className={darkFile ? "dark:hidden" : ""} />}
        width={size}
        height={size}
        draggable={false}
        className={`h-full w-full select-none object-contain ${darkFile ? "dark:hidden" : spec?.mono ? "dark:invert" : ""}`}
      />
      {darkFile && (
        <IconImage
          src={`/provider-icons/${darkFile}`}
          fallback={<Bot size={size} strokeWidth={1.7} className="hidden dark:block" />}
          width={size}
          height={size}
          draggable={false}
          className="hidden h-full w-full select-none object-contain dark:block"
        />
      )}
    </span>
  );
}
