'use client'

import { ChevronRight } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/shared/ui/Button'
import { Field } from '@/shared/ui/Field'
import { WarmSelect } from '@/shared/ui/WarmSelect'
import { inputClass } from '@/components/settings/shared'
import type { CloudSelection } from './useCloudSelection'

export function CloudProviderOptions({ selection: s }: { selection: CloudSelection }) {
  const { t } = useTranslation()
  const isProviderConfirmed = s.providerManualOverride || s.autoDetectState === 'matched'
  const needsExplicitProviderChoice = s.autoDetectState === 'unmatched' && !s.providerManualOverride
  const liveModels = s.fetchedModels.length ? s.fetchedModels : s.liveCatalogAllModels
  const choices =
    s.modelCatalogTab === 'live' && liveModels.length
      ? liveModels.map(id => ({ value: id, label: id }))
      : s.activePreset.models.map(model => ({ value: model.id, label: model.name }))
  return (
    <details
      open={s.advancedOpen}
      onToggle={event => s.setAdvancedOpen(event.currentTarget.open)}
      data-testid="wizard-advanced-options"
      className="group"
    >
      <summary className="flex cursor-pointer list-none items-center gap-1.5 py-1.5 text-[13px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] select-none [&::-webkit-details-marker]:hidden">
        <ChevronRight
          size={14}
          aria-hidden="true"
          className="shrink-0 transition-transform duration-150 group-open:rotate-90"
        />
        <span>{t('wizard.advancedOptionsSummary')}</span>
      </summary>
      <div className="space-y-4 border-t border-border pt-3">
        <p className="font-medium">
          {needsExplicitProviderChoice
            ? t('wizard.sharedPrefixChooseProviderHint', {
                defaultValue: '该密钥前缀由多家服务商共用，请点击下方签发服务商：',
              })
            : t('wizard.tier1ProviderTitle')}
        </p>
        <div className="flex flex-wrap gap-2">
          {s.resolvedPresets.map(preset => {
            const isActivePreset = isProviderConfirmed && s.presetId === preset.id
            return (
              <Button
                key={preset.id}
                variant={isActivePreset ? 'primary' : 'secondary'}
                size="sm"
                data-testid={'wizard-preset-' + preset.id}
                aria-pressed={isActivePreset}
                onClick={() => s.selectPreset(preset.id, { manual: true })}
              >
                {preset.id === 'custom' ? t('wizard.presetCustomLabel') : preset.label}
              </Button>
            )
          })}
        </div>
        {s.providerManualOverride && (
          <Button
            size="sm"
            variant="ghost"
            data-testid="wizard-reset-autodetect-btn"
            onClick={s.resetToAutoDetect}
          >
            {t('wizard.restoreAutoDetectBtn')}
          </Button>
        )}
        <div className="flex flex-wrap gap-2">
          {s.presetId !== 'custom' && (
            <Button
              size="sm"
              variant="secondary"
              data-testid="wizard-refresh-catalog-btn"
              disabled={s.refreshingCatalog}
              onClick={s.refreshCatalog}
            >
              {t('wizard.refreshCatalogBtn')}
            </Button>
          )}
          <Button
            size="sm"
            variant="secondary"
            data-testid="wizard-fetch-models-btn"
            disabled={
              !s.apiKey.trim() ||
              s.fetchingModels ||
              (!s.providerManualOverride && s.autoDetectState !== 'matched')
            }
            onClick={s.handleFetchProviderModels}
          >
            {t('wizard.fetchModelsBtn')}
          </Button>
        </div>
        {s.liveCatalogUpdatedAt > 0 && (
          <p className="text-sm text-muted-foreground" data-testid="wizard-live-catalog-meta">
            {t('wizard.liveCatalogSyncedNote', {
              date: new Date(s.liveCatalogUpdatedAt * 1000).toLocaleDateString(),
            })}
          </p>
        )}
        {s.fetchModelsFeedback && (
          <p role="status" data-testid="wizard-fetch-models-status">
            {s.fetchModelsFeedback.text}
          </p>
        )}
        {liveModels.length > 0 && (
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="secondary"
              aria-pressed={s.modelCatalogTab === 'curated'}
              onClick={() => s.setModelCatalogTab('curated')}
            >
              {t('wizard.modelTabCurated')}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              aria-pressed={s.modelCatalogTab === 'live'}
              onClick={() => s.setModelCatalogTab('live')}
            >
              {t('wizard.modelTabLive', { count: liveModels.length })}
            </Button>
          </div>
        )}
        {choices.length > 0 && (
          <WarmSelect
            value={s.modelName}
            onChange={s.editModelName}
            searchable
            testId="wizard-fetched-model-list"
            ariaLabel={t('wizard.tier2ModelsTitle', { provider: s.activePreset.label })}
            options={choices}
          />
        )}
        <Field label={t('wizard.manualModelIdLabel')}>
          <input
            ref={node => s.attachModelInput(node)}
            className={inputClass}
            data-testid="wizard-model-input"
            value={s.modelName}
            onChange={event => s.editModelName(event.target.value)}
            placeholder={t('wizard.modelInputPlaceholder')}
          />
        </Field>
        <Field label={t('Base URL')}>
          <input
            className={inputClass}
            data-testid="wizard-baseurl-input"
            type="url"
            spellCheck={false}
            value={s.baseUrl}
            onChange={event => s.editBaseUrl(event.target.value)}
          />
        </Field>
        {s.presetId === 'custom' && (
          <WarmSelect
            ariaLabel={t('wizard.customProtocolLabel')}
            value={s.customProtocol}
            onChange={value => s.setCustomProtocol(value === 'anthropic' ? 'anthropic' : 'openai')}
            options={[
              { value: 'openai', label: t('wizard.protocolOpenAi') },
              { value: 'anthropic', label: t('wizard.protocolAnthropic') },
            ]}
          />
        )}
        {(s.official || s.presetId === 'deepseek') && (
          <div
            className="space-y-2"
            data-testid={s.presetId === 'deepseek' ? 'wizard-deepseek-embed-helper' : undefined}
          >
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                checked={s.bindAllInOne}
                onChange={event => s.setBindAllInOne(event.target.checked)}
              />
              {s.presetId === 'deepseek'
                ? t(s.localEmbedAlive ? 'wizard.localEmbedDetected' : 'wizard.deepseekZeroEmbedHint')
                : t(
                    s.presetId === 'zhipu'
                      ? 'wizard.zhipuAutoBindAllInOne'
                      : 'wizard.siliconAutoBindAllInOne'
                  )}
            </label>
            {s.presetId === 'deepseek' && !s.localEmbedAlive && s.bindAllInOne && (
              <Field label={t('wizard.deepseekEmbedCompanion')}>
                <input
                  className={inputClass}
                  type="password"
                  autoComplete="off"
                  value={s.siliconEmbedKey}
                  onChange={event => s.setSiliconEmbedKey(event.target.value)}
                  placeholder={t('wizard.optionalSiliconKeyPlaceholder')}
                />
              </Field>
            )}
          </div>
        )}
      </div>
    </details>
  )
}
