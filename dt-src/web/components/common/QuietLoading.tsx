"use client";
import { useTranslation } from 'react-i18next';
import styles from './QuietLoading.module.css';
export default function QuietLoading({fill=false,className=''}:{fill?:boolean;className?:string}){
  const {t}=useTranslation();
  return <div role="status" aria-busy="true" aria-label={t('Loading...')} data-quiet-loading className={`${styles.root} ${fill?styles.fill:''} ${className}`}>
    <span aria-hidden="true" className={styles.dots}><i/><i/><i/></span>
  </div>;
}
