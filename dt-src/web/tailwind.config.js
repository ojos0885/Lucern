/** @type {import('tailwindcss').Config} */
/**
 * Theme colours live in CSS variables that hold whole colour values (`#f1ede2`,
 * and `rgba(255,255,255,0.06)` in the glass theme) rather than channel
 * triplets. Tailwind cannot fold an opacity modifier into such a value, so it
 * dropped the declaration entirely: `bg-muted/70` and every
 * `bg-[var(--muted)]/70` in the tree emitted no rule at all, which is why the
 * sidebars had no hover state, no text hierarchy and no surface tint.
 *
 * `color-mix` gives the modifier somewhere to land. At full opacity it
 * resolves to the variable untouched, so existing utilities keep their exact
 * colour, and it composes correctly with the variables that already carry an
 * alpha of their own.
 */
const alpha = name => `color-mix(in srgb, var(${name}) calc(<alpha-value> * 100%), transparent)`

module.exports = {
  darkMode: 'class',
  content: [
    './pages/**/*.{js,ts,jsx,tsx,mdx}',
    './components/**/*.{js,ts,jsx,tsx,mdx}',
    './features/**/*.{js,ts,jsx,tsx,mdx}',
    './shared/**/*.{js,ts,jsx,tsx,mdx}',
    './app/**/*.{js,ts,jsx,tsx,mdx}',
    './lib/reading-age-presentation.ts',
    './lib/growth-api.ts',
    './lib/doc-attachments.ts',
    './lib/notebook-selection-types.ts',
    './lib/question-bank-answers.ts',
  ],
  theme: {
    extend: {
      textColor: { destructive: { DEFAULT: alpha('--danger-text'), foreground: alpha('--destructive-foreground') } },
      zIndex: {
        base: '0',
        raised: '1',
        sticky: '20',
        panel: '30',
        header: '40',
        selection: '45',
        drawer: '60',
        'drawer-actions': '61',
        'menu-backdrop': '69',
        menu: '70',
        popover: '80',
        modal: '100',
        'nested-modal': '110',
        preview: '120',
        confirm: '130',
        'modal-popover': '150',
        toast: '200',
        context: '220',
        palette: '300',
        tooltip: '400',
      },
      fontFamily: {
        // Geist and Lora are Latin-only. Without an explicit CJK face after
        // them, Chinese fell through to the browser's generic `serif`/`sans`,
        // which differs per machine and per OS — a serif heading rendered its
        // Latin in Lora and its Chinese in whatever the browser happened to
        // pick. Naming the CJK faces makes both scripts deterministic and
        // pairs a Latin serif with a proper 宋体 rather than a stray fallback.
        sans: [
          'var(--font-sans)',
          'PingFang SC',
          'HarmonyOS Sans SC',
          'MiSans',
          'var(--font-sans-sc)',
          'Noto Sans SC',
          'Source Han Sans SC',
          'Hiragino Sans GB',
          'system-ui',
          'sans-serif',
        ],
        serif: [
          'var(--font-serif)',
          'var(--font-serif-sc)',
          'Noto Serif SC',
          'Source Han Serif SC',
          'Noto Serif CJK SC',
          'Songti SC',
          'Georgia',
          'serif',
        ],
      },
      colors: {
        border: alpha('--border'),
        input: alpha('--input'),
        ring: alpha('--ring'),
        background: alpha('--background'),
        foreground: alpha('--foreground'),
        primary: {
          DEFAULT: alpha('--primary'),
          foreground: alpha('--primary-foreground'),
        },
        secondary: {
          DEFAULT: alpha('--secondary'),
          foreground: alpha('--secondary-foreground'),
        },
        destructive: {
          DEFAULT: alpha('--destructive'),
          foreground: alpha('--destructive-foreground'),
        },
        muted: {
          DEFAULT: alpha('--muted'),
          foreground: alpha('--muted-foreground'),
        },
        accent: {
          DEFAULT: alpha('--accent'),
          foreground: alpha('--accent-foreground'),
        },
        popover: {
          DEFAULT: alpha('--popover'),
          foreground: alpha('--popover-foreground'),
        },
        card: {
          DEFAULT: alpha('--card'),
          foreground: alpha('--card-foreground'),
        },
        success: {
          DEFAULT: alpha('--success'),
          foreground: alpha('--success-foreground'),
          surface: alpha('--success-surface'),
        },
        warning: {
          DEFAULT: alpha('--warning'),
          foreground: alpha('--warning-foreground'),
          surface: alpha('--warning-surface'),
        },
        info: {
          DEFAULT: alpha('--info'),
          foreground: alpha('--info-foreground'),
          surface: alpha('--info-surface'),
        },
        // DESIGN.md tokens (唯一来源 ../DESIGN.md)。
        // `dt-*` 供新组件使用；存量组件仍走上面的主题色，视觉不变。
        dt: {
          primary: alpha('--dt-color-primary'),
          'on-primary': alpha('--dt-color-on-primary'),
          background: alpha('--dt-color-background'),
          surface: alpha('--dt-color-surface'),
          ink: alpha('--dt-color-ink'),
          'ink-2': alpha('--dt-color-ink-2'),
          'ink-3': alpha('--dt-color-ink-3'),
          line: alpha('--dt-color-line'),
          danger: alpha('--dt-color-danger'),
          warning: alpha('--dt-color-warning'),
          success: alpha('--dt-color-success'),
          'citation-mark': alpha('--dt-color-citation-mark'),
          'citation-mark-wash': alpha('--dt-color-citation-mark-wash'),
        },
      },
      // 圆角 / 间距 / 动效也映射成工具类（rounded-dt-xl、p-dt-md、
      // duration-short、ease-standard），新代码用它们，避免再写 12px / 200ms。
      borderRadius: {
        '2xl': 'var(--dt-radius-2xl)',
        'dt-xs': 'var(--dt-radius-xs)',
        'dt-sm': 'var(--dt-radius-sm)',
        'dt-md': 'var(--dt-radius-md)',
        'dt-lg': 'var(--dt-radius-lg)',
        'dt-xl': 'var(--dt-radius-xl)',
        'dt-2xl': 'var(--dt-radius-2xl)',
        'dt-full': 'var(--dt-radius-full)',
      },
      spacing: {
        'dt-2xs': 'var(--dt-space-2xs)',
        'dt-xs': 'var(--dt-space-xs)',
        'dt-sm': 'var(--dt-space-sm)',
        'dt-md': 'var(--dt-space-md)',
        'dt-lg': 'var(--dt-space-lg)',
        'dt-xl': 'var(--dt-space-xl)',
        'dt-2xl': 'var(--dt-space-2xl)',
        'dt-3xl': 'var(--dt-space-3xl)',
      },
      transitionDuration: {
        short: 'var(--dt-duration-short)',
        medium: 'var(--dt-duration-medium)',
        long: 'var(--dt-duration-long)',
      },
      transitionTimingFunction: {
        standard: 'var(--dt-ease-standard)',
      },
      backgroundImage: {
        'gradient-radial': 'radial-gradient(var(--tw-gradient-stops))',
        'gradient-conic': 'conic-gradient(from 180deg at 50% 50%, var(--tw-gradient-stops))',
      },
    },
  },
  plugins: [],
}
