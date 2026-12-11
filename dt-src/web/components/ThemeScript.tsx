import {
  DEFAULT_UI_LAYOUT,
  UI_LAYOUT_ATTRIBUTE,
  UI_LAYOUT_STORAGE_KEY,
} from "@/lib/ui-layout";

/**
 * ThemeScript - Initializes theme from localStorage before React hydration
 * This prevents the flash of wrong theme on page load.
 *
 * Must be a Server Component: in Next.js / React 19, <script> tags rendered
 * by Client Components are inert on the client. Rendering it from the server
 * inlines the snippet into the SSR HTML so the browser executes it before
 * hydration.
 */
export default function ThemeScript() {
  const themeScript = `
    (function() {
      try {
        const language = localStorage.getItem('deeptutor-language');
        if (language && /^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$/i.test(language)) {
          document.documentElement.lang = language.toLowerCase() === 'zh' ? 'zh-CN' : language;
        } else {
          document.documentElement.lang = 'zh-CN';
        }
      } catch { /* Preference storage is optional. */ }

      try {
        const stored = localStorage.getItem('deeptutor-theme');
        const prose = localStorage.getItem('deeptutor-prose-font') === 'serif' ? 'serif' : 'sans';
        document.documentElement.setAttribute('data-prose-font', prose);

        document.documentElement.classList.remove('dark', 'theme-light', 'theme-glass', 'theme-snow', 'theme-glacier', 'theme-study', 'theme-gemini');

        var pick = function(raw, fallback) {
          if (['glass', 'glacier', 'snow', 'study', 'gemini', 'light'].includes(raw)) return 'light';
          return raw === 'dark' ? 'dark' : fallback;
        };
        var resolvedTheme;
        if (stored === 'system') {
          var isDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
          resolvedTheme = isDark
            ? pick(localStorage.getItem('deeptutor-system-dark-theme'), 'dark')
            : pick(localStorage.getItem('deeptutor-system-light-theme'), 'light');
        } else if (stored) {
          resolvedTheme = pick(stored, '');
          if (resolvedTheme && resolvedTheme !== stored) localStorage.setItem('deeptutor-theme', resolvedTheme);
        }
        if (!resolvedTheme) {
          resolvedTheme = 'light';
        }
        document.documentElement.classList.add(resolvedTheme === 'dark' ? 'dark' : 'theme-light');
        document.documentElement.setAttribute('data-theme', resolvedTheme);
        document.documentElement.setAttribute('data-theme-mode', resolvedTheme === 'dark' ? 'dark' : 'light');
      } catch (e) {
        /* localStorage may be disabled */
      }
      // UI layout tokens (see lib/ui-layout.ts) must also paint before React.
      try {
        const layout = localStorage.getItem('${UI_LAYOUT_STORAGE_KEY}');
        document.documentElement.setAttribute(
          '${UI_LAYOUT_ATTRIBUTE}',
          '${DEFAULT_UI_LAYOUT}',
        );
        if (layout === 'modern') localStorage.setItem('${UI_LAYOUT_STORAGE_KEY}', '${DEFAULT_UI_LAYOUT}');
      } catch (e) {
        document.documentElement.setAttribute('${UI_LAYOUT_ATTRIBUTE}', '${DEFAULT_UI_LAYOUT}');
      }
    })();
  `;

  return (
    <script
      dangerouslySetInnerHTML={{ __html: themeScript }}
      suppressHydrationWarning
    />
  );
}
