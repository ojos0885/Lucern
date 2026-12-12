import type { ThemePreference } from "@/lib/theme";

export const themeChoices = [
  { value: "system", label: "System" },
  { value: "light", label: "Warm Paper" },
  { value: "dark", label: "Dark" },
] as const satisfies readonly { value: ThemePreference; label: string }[];
