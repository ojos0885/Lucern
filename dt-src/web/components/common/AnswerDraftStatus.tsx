import { useTranslation } from 'react-i18next'
import type { AnswerDraftController, DraftSnapshot } from '@/lib/answer-draft-controller'

export function AnswerDraftStatus({ state, controller }: { state: DraftSnapshot; controller: AnswerDraftController | null }) {
  const { t } = useTranslation()
  if (!controller || state.phase === 'idle') return null
  return <div role="status" data-draft-state={state.phase} className="mt-2 text-xs text-muted-foreground">
    {state.phase === 'loading' && t('Restoring answer draft…')}
    {state.phase === 'saving' && (state.localSaved ? t('Saved on this device; syncing…') : t('Saving answer draft…'))}
    {state.phase === 'saved' && <>{state.restored ? t('Draft restored') : t('Draft saved')}{state.savedAt > 0 &&
      <> · {new Date(state.savedAt * 1000).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}</>}</>}
    {state.phase === 'error' && <>
      {state.localSaved ? t('Draft kept on this device. Server save is not confirmed.') : t('Draft save is not confirmed. Keep this page open or copy your answer.')}
      <button type="button" className="ml-2 underline" onClick={() => void controller.retry()}>{t('Retry save')}</button>
    </>}
    {state.phase === 'conflict' && <>
      {t('Another draft exists on the server. Choose which answer to keep.')}
      <button type="button" className="ml-2 underline" onClick={() => void controller.keepLocal()}>{t('Keep my draft')}</button>
      <button type="button" className="ml-2 underline" onClick={controller.restoreServer}>{t('Restore server draft')}</button>
    </>}
  </div>
}
