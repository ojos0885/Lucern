import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import LearningLaunchpad from '@/components/learning/LearningLaunchpad';
import TextbookEntry from '@/components/chat/home/TextbookEntry';
const state=vi.hoisted(()=>({unavailable:''}));
vi.mock('react-i18next',()=>({useTranslation:()=>({t:(key:string)=>key})}));
vi.mock('@/hooks/useAuthStatus',()=>({useAuthStatus:()=>({learningPolicy:null})}));
vi.mock('@/hooks/useModules',()=>({useModules:()=>({available:(path:string)=>path!==state.unavailable})}));
it('keeps reading and video learning while stripped vertical exam rails stay absent',()=>{
  state.unavailable='/learning/practice';render(<LearningLaunchpad/>);
  expect(screen.queryByRole('link',{name:/Civil service/})).not.toBeInTheDocument();
  expect(screen.queryByRole('link',{name:/sprint\.title/})).not.toBeInTheDocument();
  expect(screen.getByRole('region',{name:'Learn and organize'})).toContainElement(screen.getByRole('link',{name:/Video learning/}));
  expect(screen.getByRole('link',{name:/Video learning/})).toHaveAttribute('href',expect.stringContaining('video=1'));
});
it('opens the textbook import form directly instead of generated-book history',()=>{
  render(<TextbookEntry name="Probability" onChoose={vi.fn()}/>);
  expect(screen.getByRole('link',{name:'Add a textbook'})).toHaveAttribute('href',expect.stringContaining('/knowledge-bases?create=textbook'));
});
