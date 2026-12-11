import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import ReasoningSelector from '@/components/chat/home/ReasoningSelector';
import type {LLMOption} from '@/lib/llm-options';
vi.mock('react-i18next',()=>({useTranslation:()=>({t:(key:string)=>key})}));
const option:LLMOption={profile_id:'p',model_id:'m',provider:'siliconflow',model:'deepseek-ai/DeepSeek-V4.1-Flash',model_name:'Flash',profile_name:'Local',is_active_default:true};
const selected={profile_id:'p',model_id:'m'};
it('shows English levels supported by this model and clears overrides on Auto',async()=>{
  const change=vi.fn();render(<ReasoningSelector options={[option]} value={null} activeDefault={selected} onChange={change}/>);
  const trigger=screen.getByRole('button',{name:'Reasoning effort: Auto'});fireEvent.click(trigger);
  expect(screen.getAllByRole('option').map(o=>o.textContent)).toEqual(['Auto','High','Max']);
  fireEvent.click(screen.getByRole('option',{name:'Max'}));
  expect(change).toHaveBeenLastCalledWith({...selected,reasoning_effort:'max'});
  await waitFor(()=>expect(screen.queryByRole('dialog')).not.toBeInTheDocument());fireEvent.click(trigger);
  fireEvent.click(screen.getByRole('option',{name:'Auto'}));expect(change).toHaveBeenLastCalledWith(selected);
});
it('uses live levels and exposes stale-selection recovery without mixing models',async()=>{
  const change=vi.fn();const view=render(<ReasoningSelector options={[{...option,supported_reasoning_efforts:['low','high']}]} value={{...selected,reasoning_effort:'max'}} activeDefault={selected} onChange={change}/>);
  fireEvent.click(screen.getByRole('button',{name:'Reasoning effort: Max'}));
  expect(screen.getByRole('status')).toHaveTextContent('Unsupported level; choose a new one');
  expect(screen.getAllByRole('option').map(o=>o.textContent)).toEqual(['Auto','Low','High']);
  fireEvent.click(screen.getByRole('option',{name:'Low'}));expect(change).toHaveBeenLastCalledWith({...selected,reasoning_effort:'low'});
  await waitFor(()=>expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  view.rerender(<ReasoningSelector options={[{...option,model_id:'other',provider:'unknown',model:'plain'}]} value={{profile_id:'p',model_id:'other'}} activeDefault={selected} onChange={change}/>);
  expect(screen.getByRole('button',{name:'Reasoning effort: Auto'})).toBeDisabled();
});
it('supports keyboard navigation, Escape, outside dismissal and focus restoration',async()=>{
  render(<ReasoningSelector options={[option]} value={{...selected,reasoning_effort:'high'}} activeDefault={selected} onChange={vi.fn()}/>);
  const trigger=screen.getByRole('button',{name:'Reasoning effort: High'});fireEvent.click(trigger);
  const high=screen.getByRole('option',{name:'High'}),max=screen.getByRole('option',{name:'Max'});max.scrollIntoView=vi.fn();
  await waitFor(()=>expect(high).toHaveFocus());fireEvent.keyDown(high,{key:'End'});expect(max).toHaveFocus();
  fireEvent.keyDown(max,{key:'Escape'});expect(trigger).toHaveFocus();expect(trigger).toHaveAttribute('aria-expanded','false');
  await waitFor(()=>expect(screen.queryByRole('dialog')).not.toBeInTheDocument());fireEvent.click(trigger);fireEvent.mouseDown(document.body);expect(trigger).toHaveAttribute('aria-expanded','false');
});
