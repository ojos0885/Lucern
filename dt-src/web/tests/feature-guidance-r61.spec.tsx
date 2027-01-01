import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import HelpPage from '@/app/(utility)/help/page';
import ContextFeatureGuide from '@/components/help/ContextFeatureGuide';
import FeatureGuideArticle from '@/components/help/FeatureGuideArticle';
import { PageChromeProvider } from '@/components/layout/PageChrome';
import { FEATURE_GUIDES } from '@/lib/feature-help-content';
import { helpTopicFor, safeHelpReturn } from '@/lib/feature-help-routes';
import en from '@/locales/en/guide.json';
import zh from '@/locales/zh/guide.json';

const navMock = vi.hoisted(() => ({
  search: '',
  language: 'zh',
}));

vi.mock('next/navigation', () => ({
  useSearchParams: () => new URLSearchParams(navMock.search),
  usePathname: () => '/help',
}));

vi.mock('next/link', () => ({
  default: ({
    children,
    href,
    prefetch: _prefetch,
    ...rest
  }: {
    children: ReactNode;
    href: string;
    prefetch?: boolean;
  }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: navMock.language },
  }),
}));

afterEach(() => {
  cleanup();
  navMock.search = '';
  navMock.language = 'zh';
});

it('routes every module surface to its own accurate guide', () => {
  const routes: Record<string, string> = {
    '/space/personas': 'personas',
    '/memory': 'memory',
    '/learning/reading/materials': 'materials',
    '/learning/watching': 'materials',
    '/learning': 'quickstart',
    '/knowledge-bases': 'knowledge',
    '/learning/practice': 'practice',
    '/notebooks': 'notes',
    '/space': 'notes',
    '/space/questions': 'review',
    '/settings/display': 'settings',
    '/settings/appearance': 'settings',
    '/settings/llm': 'models',
    '/settings/connections': 'models',
    '/settings/usage': 'billing',
    '/chat': 'chat',
  };

  for (const [path, id] of Object.entries(routes)) {
    expect(helpTopicFor(path)).toBe(id);
    const guide = FEATURE_GUIDES.find((row) => row.id === id)!;
    expect(guide).toBeTruthy();
    expect(guide.steps.length).toBeGreaterThanOrEqual(3);
    expect(guide.saved).toBeTruthy();
    expect(guide.costs).toBeTruthy();
    for (const key of [
      guide.title,
      guide.intro,
      guide.ready,
      guide.saved!,
      guide.costs!,
      guide.recovery,
      guide.action,
      ...guide.steps,
      ...(guide.questions ?? []).flatMap(({ question, answer }) => [question, answer]),
    ]) {
      expect((en as Record<string, string>)[key]).toBeTruthy();
      expect((zh as Record<string, string>)[key]).toMatch(/[\u4e00-\u9fff]/);
    }
  }
});

it('defaults /help to quickstart onboarding with unique non-boilerplate module copy', () => {
  expect(FEATURE_GUIDES[0].id).toBe('quickstart');
  const readys = new Set(FEATURE_GUIDES.map((g) => g.ready));
  const recoveries = new Set(FEATURE_GUIDES.map((g) => g.recovery));
  expect(readys.size).toBe(FEATURE_GUIDES.length);
  expect(recoveries.size).toBe(FEATURE_GUIDES.length);
  for (const guide of FEATURE_GUIDES) {
    expect(guide.href.startsWith('/')).toBe(true);
    expect(guide.example).toBeTruthy();
    expect((zh as Record<string, string>)[guide.title]).toMatch(/[\u4e00-\u9fff]/);
  }
});

it('keeps external and malformed return links outside the help navigation', () => {
  for (const path of [
    '//external.example',
    '/kanban\\evil',
    '/settings?redirect=//other',
    'javascript:alert(1)',
    '/login',
    '/kanban',
  ]) {
    expect(safeHelpReturn(path)).toBe('/chat');
  }
  for (const allowed of ['/notebooks', '/notebooks/n1', '/courses/c1', '/session-handoff']) {
    expect(safeHelpReturn(allowed)).toBe(allowed);
  }
});

it('renders beginner-friendly quickstart onboarding on /help and supports live search filtering', () => {
  navMock.language = 'zh';
  render(<HelpPage />);
  const topics = screen.getByRole('navigation', { name: 'Help topics' });
  expect(topics).toHaveAccessibleName();
  expect(topics.closest('aside')).toBeNull();
  expect(screen.getByRole('heading', { name: 'Lucern 使用说明与新手引导' })).toBeTruthy();
  expect(screen.getByText('新手推荐 3 步快速路径')).toBeTruthy();
  expect(screen.getByRole('heading', { name: '新手快速上手' })).toBeTruthy();

  const searchInput = screen.getByRole('textbox', {
    name: '搜索模块或问题（如 401、视频）…',
  });
  fireEvent.change(searchInput, { target: { value: '401' } });
  expect(screen.getByRole('link', { name: '配置模型与网络代理连接' })).toBeTruthy();
  expect(screen.queryByRole('link', { name: '外观与工作台设置' })).toBeNull();

  fireEvent.click(screen.getByRole('button', { name: '清空搜索' }));
  expect(screen.getByRole('link', { name: '外观与工作台设置' })).toBeTruthy();
});

it('documents both themes, billing, and the fallback from retired topics', () => {
  const appearance = render(<FeatureGuideArticle topic="settings" showAction />);
  expect(appearance.container.textContent).toContain('暖纸日间和暖深夜间');
  expect(appearance.container.querySelector('a[href="/settings/appearance"]')).toBeTruthy();
  cleanup();
  render(<FeatureGuideArticle topic="billing" showAction />);
  expect(screen.getByRole('heading', { name: '用量热力图、速度指标与学习账单' })).toBeVisible();
  cleanup();
  render(<FeatureGuideArticle topic="mcp" />);
  expect(screen.getByRole('heading', { name: '新手快速上手' })).toBeVisible();
  expect(screen.queryByText('MCP')).toBeNull();
});

it('opens ContextFeatureGuide in a right-hand overlay drawer without squeezing page content and closes on Escape or backdrop click', async () => {
  render(
    <PageChromeProvider>
      <ContextFeatureGuide path="/learning/reading/materials" />
    </PageChromeProvider>,
  );

  const trigger = screen.getByRole('button', { name: 'How to use this page' });
  expect(trigger).toHaveAttribute('aria-expanded', 'false');
  expect(screen.queryByRole('dialog')).toBeNull();

  fireEvent.click(trigger);

  const dialog = screen.getByRole('dialog');
  expect(dialog).toBeInTheDocument();
  expect(dialog.getAttribute('aria-modal')).toBe('true');
  // Link to all guides lives inside the drawer footer, not jammed into the header
  expect(dialog.querySelector('a[href^="/help"]')).not.toBeNull();
  expect(await screen.findByRole('heading', { name: '教材精读与公式框选' })).toBeInTheDocument();

  // Escape closes the drawer cleanly
  fireEvent.keyDown(window, { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

  // Reopen and close via backdrop click
  fireEvent.click(screen.getByRole('button', { name: 'How to use this page' }));
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  const backdrop = document.querySelector('[data-context-guide-backdrop]') as HTMLElement;
  expect(backdrop).not.toBeNull();
  fireEvent.click(backdrop);
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
});
