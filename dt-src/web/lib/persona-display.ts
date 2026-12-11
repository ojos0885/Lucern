import type { PersonaInfo } from './personas-api';
const presets:Record<string,{description:string;zhName:string;enName:string;zhDescription:string}> = {
  peer:{description:'Curious study partner who thinks alongside you, challenges ideas, and explores together',zhName:'学习同伴',enName:'Study peer',zhDescription:'和你一起思考、讨论与验证想法，适合共同探索问题。'},
  teacher:{description:'Patient Socratic tutor who guides through questions instead of giving direct answers',zhName:'启发老师',enName:'Guided teacher',zhDescription:'通过耐心提问和逐步提示，帮助你理解思路和原理。'},
  'research-assistant':{description:'Rigorous research assistant focused on citations, methodology, and critical analysis',zhName:'研究助手',enName:'Research assistant',zhDescription:'重视来源引用、研究方法和批判性分析，适合资料研究。'},
};
/** Translate shipped display copy, never rewrite user-authored personas or IDs. */
export function personaDisplay(persona:Pick<PersonaInfo,'name'|'description'>,language:string){
  const preset=presets[persona.name];
  if(preset && persona.description.replace(/\s+/g,' ').trim()===preset.description){
    return {name:language.startsWith('zh')?preset.zhName:preset.enName,description:language.startsWith('zh')?preset.zhDescription:preset.description};
  }
  if(persona.name.startsWith('learning-role-') && persona.description.includes(' · ')){
    const [name,...description]=persona.description.split(' · ');return {name,description:description.join(' · ')};
  }
  return {name:persona.name,description:persona.description};
}
export function defaultPersonaLabel(name:string,language:string){
  const preset=presets[name];return preset?(language.startsWith('zh')?preset.zhName:preset.enName):name;
}
