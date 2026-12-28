"use client";

import { Search } from "lucide-react";
import { useTranslation } from "react-i18next";
import { triggerStudioPalette } from "@/lib/studio-chrome";
import { Button } from "@/shared/ui/Button";

/** The sidebar owns the one global search dialog, including on direct entry. */
export default function SearchPage() {
  const { t } = useTranslation();
  return (
    <section className="mx-auto flex h-full w-full max-w-xl flex-col justify-center gap-4 px-8">
      <h1 className="text-xl font-semibold">{t("navigation.search")}</h1>
      <Button type="button" variant="secondary" icon={<Search size={16} />}
        aria-haspopup="dialog" onClick={() => triggerStudioPalette("open")}>
        {t("navigation.searchEverything")}
      </Button>
    </section>
  );
}
