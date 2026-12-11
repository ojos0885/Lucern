"use client";
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useRecoveryPrincipal } from '@/hooks/useRecoveryPrincipal';
import { recoveryPrincipal } from '@/lib/recovery-principal';
import { listPersonas, type PersonaInfo } from '@/lib/personas-api';
import { personaDisplay } from '@/lib/persona-display';
export function usePersonaLabel(value:string) {
  const {t,i18n}=useTranslation();const owner=useRecoveryPrincipal();
  const [resolved,setResolved]=useState<{owner:string|null;id:string;persona?:PersonaInfo}|null>(null);
  useEffect(()=>{if(!value)return;let alive=true;
    void listPersonas().then(rows=>{if(alive && owner===recoveryPrincipal())setResolved({owner,id:value,persona:rows.find(row=>row.name===value)})}).catch(()=>undefined);
    return()=>{alive=false};
  },[value,owner]);
  if(!value)return t('Default');
  return resolved?.owner===owner && resolved.id===value && resolved.persona ? personaDisplay(resolved.persona,i18n.language).name : t('Response style');
}
