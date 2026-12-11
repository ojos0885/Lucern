"use client";
import {useTranslation} from 'react-i18next';
import {useCallback} from 'react';
import en from '@/locales/en/task-flow.json';
import zh from '@/locales/zh/task-flow.json';
/** Loaded with task surfaces; never imported by the app shell. */
export function useTaskFlowText(){
 const {i18n}=useTranslation();const copy:Record<string,string>=i18n?.language?.startsWith('zh')?zh:en;
 return useCallback((key:string)=>copy[key]??key,[copy]);
}
