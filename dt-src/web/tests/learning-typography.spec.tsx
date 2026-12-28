import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import postcss from 'postcss';
import SimpleMarkdownRenderer from '@/components/common/SimpleMarkdownRenderer';
import RichMarkdownRenderer from '@/components/common/RichMarkdownRenderer';
import { initI18n } from '@/i18n/init';

beforeEach(() => { initI18n('en'); });
const text = '## Standardization\n\n[原文] Normal distributions share one standard form. [p.58](#page-58)\n\n[推导] Subtract the mean, then divide by the standard deviation.\n\n| Symbol | Meaning |\n| --- | --- |\n| sigma | standard deviation |';

describe('shared learning typography', () => {
  it('keeps Chinese heading links in the current answer when earlier answers repeat the heading', () => {
    render(<SimpleMarkdownRenderer content="## 正态分布" />);
    const {container}=render(<SimpleMarkdownRenderer content={'[回到定义](#正态分布)\n\n## 正态分布'} />);
    const own=container.querySelector('h2')!;const scroll=vi.fn();own.scrollIntoView=scroll;
    fireEvent.click(screen.getByRole('link',{name:'回到定义'}));
    expect(own).toHaveAttribute('id','正态分布');expect(scroll).toHaveBeenCalledTimes(1);
  });
  it('generates a usable Chinese contents link with the same heading ID', () => {
    render(<RichMarkdownRenderer content={'[TOC]\n\n## 标准化'} enableMath />);
    expect(decodeURIComponent(screen.getByRole('link',{name:'标准化'}).getAttribute('href')!)).toBe('#标准化');
    expect(screen.getByRole('heading',{name:'标准化'})).toHaveAttribute('id','标准化');
  });
  it.each([SimpleMarkdownRenderer, RichMarkdownRenderer])('keeps labelled evidence, heading semantics and keyboard-reachable tables', async Renderer => {
    const { container } = render(<Renderer content={text} variant="prose" />);
    expect(screen.getByRole('heading',{level:2})).toHaveTextContent('Standardization');
    expect(screen.getByText('Textbook excerpt')).toBeInTheDocument();
    expect(screen.getByText('Derivation')).toBeInTheDocument();
    expect(screen.getByRole('link',{name:'p.58'})).toHaveAttribute('href','#page-58');
    const table=screen.getByRole('region',{name:'Scrollable table'});
    expect(table).toHaveAttribute('tabindex','0');table.focus();expect(table).toHaveFocus();
    expect(screen.getAllByRole('columnheader').every(header=>header.getAttribute('scope')==='col')).toBe(true);
    expect(container.querySelector('[data-md-variant="prose"]')).toHaveClass('dt-learning-prose');
    expect(container.querySelector('[data-answer-band="source"]')).toHaveTextContent('Normal distributions share one standard form.');
  });
  it('uses identical text density and evidence structure when streamed math activates the rich renderer', async () => {
    const a=render(<SimpleMarkdownRenderer content={text} variant="prose" />);
    const rootClass=a.container.firstElementChild!.className;
    const bands=[...a.container.querySelectorAll('[data-answer-band]')].map(node=>node.getAttribute('data-answer-band'));
    a.unmount();
    const b=render(<RichMarkdownRenderer content={text+'\n\n$$\nZ=\\frac{X-\\mu}{\\sigma}\n$$'} variant="prose" enableMath />);
    await waitFor(()=>expect(b.container.querySelector('.katex-display')).not.toBeNull());
    expect(b.container.firstElementChild!.className).toBe(rootClass);
    expect([...b.container.querySelectorAll('[data-answer-band]')].map(node=>node.getAttribute('data-answer-band'))).toEqual(bands);
  });
  it('copies the original formula without placing the control inside the formula scroll region', async () => {
    const copy=vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:copy}});
    const tex='P(X\\le x)=\\Phi\\left(\\frac{x-\\mu}{\\sigma}\\right)' + '+a'.repeat(6) + '\\sin(x)';
    render(<RichMarkdownRenderer content={'$$\n'+tex+'\n$$'} variant="prose" enableMath />);
    const button=await screen.findByRole('button',{name:/Copy formula as LaTeX:/});
    expect(button).toHaveAccessibleName("Copy formula as LaTeX: " + tex);
    expect(button.closest('.katex-display')).toBeNull();
    expect(screen.getByRole('group',{name:'Scrollable formula'})).toHaveAttribute('tabindex','0');
    fireEvent.click(button);await waitFor(()=>expect(copy).toHaveBeenCalledWith(tex));
    expect(await screen.findByText('Formula copied')).toBeInTheDocument();
  });
  it('preserves raw source line mapping while rendering evidence paragraphs', () => {
    const {container}=render(<RichMarkdownRenderer content={'# Topic\n\n[原文] Source.\n\nPlain.'} trackSourceLines />);
    expect(container.querySelector('[data-source-line="3"]')).toHaveTextContent('Source.');
    expect(container.querySelector('[data-source-line="5"]')).toHaveTextContent('Plain.');
  });
  it('does not expand trace output into learning paragraphs or add evidence panels there', () => {
    const {container}=render(<SimpleMarkdownRenderer content="[原文] Trace content" variant="trace" />);
    expect(container.querySelector('[data-answer-band]')).toBeNull();
    expect(container.firstElementChild).not.toHaveClass('dt-learning-prose');
  });
  it('keeps reader preferences authoritative and constrains scrolling to content regions', () => {
    const css=readFileSync(path.join(process.cwd(),'app/learning-typography.css'),'utf8');
    const ast=postcss.parse(css);
    const declarations=(selector:string)=>{const result:Record<string,string>={};ast.walkRules(selector,rule=>{rule.walkDecls(d=>{result[d.prop]=d.value;});});return result;};
    expect(declarations('.md-renderer.dt-reader-content')).toMatchObject({'font-size':'inherit','font-family':'inherit','line-height':'inherit','max-inline-size':'100%','color':'inherit'});
    expect(declarations('.md-renderer[data-md-variant] .dt-markdown-table')).toMatchObject({'overflow-x':'auto','max-inline-size':'100%'});
    expect(declarations('.dt-math-display > .katex-display')).toMatchObject({'overflow-x':'auto'});
    expect(declarations('.dt-math-display > .dt-math-copy-control')).toMatchObject({position:'static'});
    expect(css).not.toMatch(/animation\s*:|transition\s*:|!important/);
    const {container}=render(<RichMarkdownRenderer content="Stored reader text" className="dt-reader-content" />);
    expect(container.firstElementChild).toHaveClass('dt-reader-content');
  });
});

it.each([SimpleMarkdownRenderer, RichMarkdownRenderer])('breaks long prose only at sentence boundaries while preserving text and citations', Renderer => {
  const sentence='当事件 A 已经发生时，样本空间缩小到 A，所有讨论都以这一条件为前提。';
  const raw=sentence.repeat(10);
  const {container}=render(<Renderer content={raw+' [p.25](#page-25)'} variant="prose" />);
  expect(container.querySelectorAll('.dt-reading-chunk').length).toBeGreaterThan(1);
  expect(container.textContent).toBe(raw+' p.25');
  expect(screen.getByRole('link',{name:'p.25'})).toHaveAttribute('href','#page-25');
  expect(container.firstElementChild).toHaveClass('font-sans');
});
