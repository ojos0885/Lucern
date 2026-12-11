const routes=/^\/(?:chat|reading|learning|space\/(?:questions|notebooks)|partners)(?:\/[^?#]*)?$/;
const queryKeys=new Set(['dt_workspace','workspace','material_id','book_id','kb_name','kb_id','page','locator','chapter','chapter_id','plan_id','session_id','quiz_id','practice_id','task_id','unit','tab','note_id','notebook_id','record_id','course','session','question','from']);
export function safeLearningHref(input:string):string|null{
  if(!input.startsWith('/')||input.startsWith('//')||/[\\\u0000-\u0020]/.test(input))return null;
  try{const url=new URL(input,'http://task.local');if(url.origin!=='http://task.local'||!routes.test(url.pathname))return null;
    const reader = /^\/learning\/reading\/[\w-]+(?:\/sessions\/[\w-]+)?$/.test(url.pathname);
    const query = url.searchParams;
    const single = (key: string, pattern: RegExp) =>
      query.getAll(key).length === 1 && pattern.test(query.get(key) ?? '');
    const material = reader && single('material', /^[\w-]{1,160}$/);
    const revision = material && single('rev', /^[1-9]\d{0,8}$/);
    const timed = revision && single('cue', /^[1-9]\d{0,8}$/) &&
      single('at', /^\d{1,9}(?:\.\d{1,3})?$/);
    for (const key of [...query.keys()]) {
      if (queryKeys.has(key) || (key === 'material' && material) || (key === 'rev' && revision) ||
          ((key === 'at' || key === 'cue') && timed)) continue;
      query.delete(key);
    }
    url.hash='';return `${url.pathname}${url.search}`;
  }catch{return null;}
}
export function taskSourceNote(label:string,href:string):string{
  const safe=safeLearningHref(href);return safe?`[${label.replace(/[\[\]\r\n]/g,' ').slice(0,160)}](${safe.replace(/\(/g,'%28').replace(/\)/g,'%29')})`:'';
}
export function taskLearningLinks(note:string):{label:string;href:string}[]{
  return [...note.matchAll(/\[([^\]\n]{1,160})\]\(([^)\n]+)\)/g)].flatMap(match=>{
    const href=safeLearningHref(match[2]);return href?[{label:match[1],href}]:[];
  }).slice(0,6);
}
export function taskNoteText(note:string):string{
  return note.replace(/\[([^\]\n]{1,160})\]\(([^)\n]+)\)/g,(raw,_label,href)=>safeLearningHref(href)?'':raw).trim();
}
