import {fireEvent,render,screen} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {ScopeSelector} from '@/components/chat/home/ScopeSelector';
import QuietLoading from '@/components/common/QuietLoading';
import {personaDisplay} from '@/lib/persona-display';
import {readSearchScope,SEARCH_SCOPE_STORAGE_KEY} from '@/lib/search-scope';
vi.mock('react-i18next',()=>({useTranslation:()=>({t:(key:string)=>key})}));
it('translates shipped display copy without modifying user-authored persona text',()=>{
 const description='Patient Socratic tutor who guides through questions instead of giving direct answers';
 expect(personaDisplay({name:'teacher',description},'zh').name).toBe('启发老师');
 expect(personaDisplay({name:'teacher',description:'My own tutor'},'zh')).toEqual({name:'teacher',description:'My own tutor'});
});
it('migrates removed scopes so stale stored choices cannot silently narrow new questions',()=>{
 for(const old of ['selected','section']){localStorage.setItem(SEARCH_SCOPE_STORAGE_KEY,old);expect(readSearchScope()).toBe('book');expect(localStorage.getItem(SEARCH_SCOPE_STORAGE_KEY)).toBe('book')}
 localStorage.removeItem(SEARCH_SCOPE_STORAGE_KEY);
});
it('offers only the book and web choices with working keyboard selection',()=>{
 const change=vi.fn();render(<ScopeSelector value="book" onChange={change}/>);expect(screen.getAllByRole('radio')).toHaveLength(2);
 fireEvent.keyDown(screen.getByRole('radio',{name:'This book'}),{key:'ArrowRight'});expect(change).toHaveBeenCalledWith('web');expect(screen.getByRole('radio',{name:'Web allowed'})).toHaveFocus();
});
it('replaces visual loading text while retaining an accessible status',()=>{
 render(<QuietLoading/>);expect(screen.getByRole('status',{name:'Loading...'})).toHaveTextContent('');expect(screen.getByRole('status')).toHaveAttribute('aria-busy','true');
});
