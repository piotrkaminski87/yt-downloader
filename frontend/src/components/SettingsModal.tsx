import React, { useEffect, useState } from 'react';
import {
  X,
  Settings,
  Folder,
  Gauge,
  Globe,
  Loader2,
  CheckCircle2,
  AlertCircle,
  RotateCcw,
  Save,
  Sliders,
  Download,
} from 'lucide-react';
import { api } from '../services/api';
import { useTranslation } from '../hooks/useTranslation';
import {
  AppSettings,
  AudioBitrate,
  DownloadMode,
  FolderOrganizationTemplate,
  VideoQuality,
} from '../types';

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSettingsSaved?: (settings: AppSettings) => void;
}

type SettingsTab = 'downloads' | 'processing' | 'network';

interface ToggleSwitchProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
}

const PillToggleSwitch: React.FC<ToggleSwitchProps> = ({
  checked,
  onChange,
  label,
  description,
  disabled,
}) => {
  return (
    <div
      onClick={() => !disabled && onChange(!checked)}
      className={`flex items-center justify-between p-3.5 rounded-2xl border transition-all duration-150 select-none ${
        disabled
          ? 'opacity-50 cursor-not-allowed bg-slate-100/50 dark:bg-white/[0.01] border-slate-200 dark:border-white/5'
          : 'cursor-pointer bg-slate-50/70 hover:bg-slate-100 dark:bg-white/[0.02] dark:hover:bg-white/[0.04] border-slate-200 dark:border-white/[0.08] hover:border-slate-300 dark:hover:border-white/15'
      }`}
    >
      <div className="pr-3 min-w-0">
        <div className="text-xs font-semibold text-slate-800 dark:text-slate-200 tracking-tight">
          {label}
        </div>
        {description && (
          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 leading-snug">
            {description}
          </div>
        )}
      </div>

      <div
        className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors duration-200 ease-in-out border-2 border-transparent ${
          checked ? 'bg-blue-600 dark:bg-blue-500' : 'bg-slate-300 dark:bg-slate-700'
        }`}
      >
        <span
          className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-md transition duration-200 ease-in-out ${
            checked ? 'translate-x-4' : 'translate-x-0'
          }`}
        />
      </div>
    </div>
  );
};

export const SettingsModal: React.FC<SettingsModalProps> = ({
  isOpen,
  onClose,
  onSettingsSaved,
}) => {
  const { t } = useTranslation();

  const [activeTab, setActiveTab] = useState<SettingsTab>('downloads');
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const [statusMessage, setStatusMessage] = useState<{
    type: 'success' | 'error';
    text: string;
  } | null>(null);

  // Form states
  const [proxyUrl, setProxyUrl] = useState<string>('');
  const [defaultDownloadDir, setDefaultDownloadDir] = useState<string>('');
  const [folderTemplate, setFolderTemplate] =
    useState<FolderOrganizationTemplate>('flat');
  const [defaultMode, setDefaultMode] = useState<DownloadMode>('mp3');
  const [defaultAudioBitrate, setDefaultAudioBitrate] =
    useState<AudioBitrate>('320');
  const [defaultVideoQuality, setDefaultVideoQuality] =
    useState<VideoQuality>('1080p');
  const [rateLimitKbps, setRateLimitKbps] = useState<string>('');
  const [embedMetadata, setEmbedMetadata] = useState<boolean>(true);
  const [normalizeAudio, setNormalizeAudio] = useState<boolean>(false);
  const [removeSponsors, setRemoveSponsors] = useState<boolean>(false);
  const [splitChapters, setSplitChapters] = useState<boolean>(false);
  const [minimizeToTray, setMinimizeToTray] = useState<boolean>(true);
  const [enableClipboardMonitor, setEnableClipboardMonitor] = useState<boolean>(true);
  const [maxConcurrentDownloads, setMaxConcurrentDownloads] = useState<number>(2);
  const [postQueueAction, setPostQueueAction] = useState<string>('none');

  useEffect(() => {
    if (isOpen) {
      loadSettings();
    }
  }, [isOpen]);

  const loadSettings = async () => {
    setIsLoading(true);
    setStatusMessage(null);
    try {
      const data = await api.getSettings();
      setProxyUrl(data.proxy_url || '');
      setDefaultDownloadDir(data.default_download_dir || '');
      setFolderTemplate(data.folder_template || 'flat');
      const rawMode = String(data.default_mode || (data as any).default_format || 'mp3').toLowerCase();
      setDefaultMode(rawMode === 'video' || rawMode === 'mp4' ? 'video' : 'mp3');
      setDefaultAudioBitrate(data.default_audio_bitrate || '320');
      setDefaultVideoQuality(data.default_video_quality || '1080p');
      setRateLimitKbps(
        data.rate_limit_kbps !== null && data.rate_limit_kbps !== undefined
          ? String(data.rate_limit_kbps)
          : ''
      );
      setEmbedMetadata(data.embed_metadata ?? true);
      setNormalizeAudio(data.normalize_audio ?? false);
      setRemoveSponsors(data.remove_sponsors ?? false);
      setSplitChapters(data.split_chapters ?? false);
      setMinimizeToTray(data.minimize_to_tray ?? true);
      setEnableClipboardMonitor(data.enable_clipboard_monitor ?? true);
      setMaxConcurrentDownloads(data.max_concurrent_downloads || 2);
      setPostQueueAction(data.post_queue_action || 'none');
    } catch (err: any) {
      setStatusMessage({
        type: 'error',
        text: t('settings.saveError', { error: err.message || err }),
      });
    } finally {
      setIsLoading(false);
    }
  };

  const [isBrowsingFolder, setIsBrowsingFolder] = useState<boolean>(false);

  const handleBrowseFolder = async () => {
    setIsBrowsingFolder(true);
    try {
      const folder = await api.selectFolder(defaultDownloadDir || undefined);
      if (folder) {
        setDefaultDownloadDir(folder);
      }
    } catch (err) {
      console.error('Folder selection failed:', err);
    } finally {
      setIsBrowsingFolder(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSaving(true);
    setStatusMessage(null);

    const parsedRateLimit = rateLimitKbps.trim()
      ? parseInt(rateLimitKbps.trim(), 10)
      : null;

    try {
      const updated = await api.updateSettings({
        proxy_url: proxyUrl.trim() || '',
        default_download_dir: defaultDownloadDir.trim() || undefined,
        folder_template: folderTemplate,
        default_mode: defaultMode,
        default_format: defaultMode,
        default_audio_bitrate: defaultAudioBitrate,
        default_video_quality: defaultVideoQuality,
        rate_limit_kbps: isNaN(parsedRateLimit as number) ? null : parsedRateLimit,
        embed_metadata: embedMetadata,
        normalize_audio: normalizeAudio,
        remove_sponsors: removeSponsors,
        split_chapters: splitChapters,
        minimize_to_tray: minimizeToTray,
        enable_clipboard_monitor: enableClipboardMonitor,
        max_concurrent_downloads: maxConcurrentDownloads,
        post_queue_action: postQueueAction,
      });

      setStatusMessage({
        type: 'success',
        text: t('settings.saveSuccess'),
      });
      if (onSettingsSaved) {
        onSettingsSaved(updated);
      }
    } catch (err: any) {
      const errMsg = err?.message || (typeof err === 'string' ? err : JSON.stringify(err));
      setStatusMessage({
        type: 'error',
        text: t('settings.saveError', { error: errMsg }),
      });
    } finally {
      setIsSaving(false);
    }
  };

  const handleReset = async () => {
    if (
      !window.confirm(
        t('settings.resetDefaults') + '?'
      )
    ) {
      return;
    }
    setIsSaving(true);
    setStatusMessage(null);
    try {
      const defs = await api.resetSettings();
      setProxyUrl('');
      setDefaultDownloadDir('');
      setFolderTemplate(defs.folder_template);
      setDefaultMode(defs.default_mode);
      setDefaultAudioBitrate(defs.default_audio_bitrate);
      setDefaultVideoQuality(defs.default_video_quality);
      setRateLimitKbps('');
      setEmbedMetadata(defs.embed_metadata);
      setNormalizeAudio(defs.normalize_audio);
      setRemoveSponsors(defs.remove_sponsors);
      setSplitChapters(defs.split_chapters);
      setMaxConcurrentDownloads(2);
      setPostQueueAction('none');
      setStatusMessage({
        type: 'success',
        text: t('settings.saveSuccess'),
      });
      if (onSettingsSaved) {
        onSettingsSaved(defs);
      }
    } catch (err: any) {
      setStatusMessage({
        type: 'error',
        text: t('settings.saveError', { error: err.message || err }),
      });
    } finally {
      setIsSaving(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 dark:bg-[#030712]/80 backdrop-blur-xl animate-in fade-in duration-150">
      <div className="glass-panel rounded-3xl w-full max-w-2xl max-h-[90vh] flex flex-col shadow-2xl overflow-hidden border border-slate-200 dark:border-white/10 relative">
        {/* Subtle Specular Rim */}
        <div className="absolute top-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-slate-400/20 dark:via-white/20 to-transparent pointer-events-none" />

        {/* Modal Header */}
        <div className="px-6 py-4 border-b border-slate-200 dark:border-white/[0.08] flex items-center justify-between bg-slate-50/50 dark:bg-white/[0.02]">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-blue-50 dark:bg-gradient-to-tr dark:from-blue-600/20 dark:to-violet-600/20 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-500/25 flex items-center justify-center shadow-inner">
              <Settings className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-900 dark:text-white tracking-tight">
                {t('settings.title')}
              </h2>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white p-1.5 rounded-xl glass-pill hover:bg-slate-200 dark:hover:bg-white/[0.08] transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Tab Navigation */}
        <div className="flex items-center gap-1.5 px-6 pt-3 border-b border-slate-200 dark:border-white/[0.08] bg-slate-50/30 dark:bg-white/[0.01]">
          <button
            type="button"
            onClick={() => setActiveTab('downloads')}
            className={`flex items-center gap-2 px-3.5 py-2 text-xs font-semibold rounded-t-xl border-b-2 transition-all duration-150 ${
              activeTab === 'downloads'
                ? 'border-blue-600 text-blue-600 dark:text-blue-400 bg-white/70 dark:bg-white/[0.04]'
                : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <Download className="w-3.5 h-3.5" />
            <span>{t('settings.tabDownloads')}</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('processing')}
            className={`flex items-center gap-2 px-3.5 py-2 text-xs font-semibold rounded-t-xl border-b-2 transition-all duration-150 ${
              activeTab === 'processing'
                ? 'border-blue-600 text-blue-600 dark:text-blue-400 bg-white/70 dark:bg-white/[0.04]'
                : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <Sliders className="w-3.5 h-3.5" />
            <span>{t('settings.tabProcessing')}</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('network')}
            className={`flex items-center gap-2 px-3.5 py-2 text-xs font-semibold rounded-t-xl border-b-2 transition-all duration-150 ${
              activeTab === 'network'
                ? 'border-blue-600 text-blue-600 dark:text-blue-400 bg-white/70 dark:bg-white/[0.04]'
                : 'border-transparent text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <Globe className="w-3.5 h-3.5" />
            <span>{t('settings.tabNetwork')}</span>
          </button>
        </div>

        {/* Modal Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-5 text-sm scrollbar-thin scrollbar-thumb-slate-800">
          {statusMessage && (
            <div
              className={`p-3 rounded-xl border flex items-center gap-2.5 text-xs font-medium ${
                statusMessage.type === 'success'
                  ? 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800/50 text-emerald-800 dark:text-emerald-300'
                  : 'bg-rose-50 dark:bg-rose-950/40 border-rose-200 dark:border-rose-800/50 text-rose-800 dark:text-rose-300'
              }`}
            >
              {statusMessage.type === 'success' ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
              ) : (
                <AlertCircle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0" />
              )}
              <span>{statusMessage.text}</span>
            </div>
          )}

          <form onSubmit={handleSave} id="settings-form" className="space-y-4">
            {/* Tab 1: Pobieranie i Formaty */}
            {activeTab === 'downloads' && (
              <div className="space-y-4 animate-in fade-in duration-150">
                {/* Unified Target Folder Input Group */}
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                    <Folder className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                    <span>{t('settings.outputDir')}</span>
                  </label>
                  <div className="flex rounded-xl overflow-hidden border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#030712]/80 focus-within:border-blue-500/60 focus-within:ring-2 focus-within:ring-blue-500/20 transition-all">
                    <input
                      type="text"
                      value={defaultDownloadDir}
                      onChange={(e) => setDefaultDownloadDir(e.target.value)}
                      placeholder={t('bulkInput.defaultFolder')}
                      className="flex-1 bg-transparent px-3.5 py-2.5 text-xs text-slate-800 dark:text-slate-200 placeholder-slate-400 dark:placeholder-slate-600 focus:outline-none font-mono"
                    />
                    <button
                      type="button"
                      onClick={handleBrowseFolder}
                      disabled={isBrowsingFolder}
                      className="px-4 py-2.5 bg-slate-200/70 hover:bg-slate-200 dark:bg-white/[0.06] dark:hover:bg-white/[0.1] text-slate-700 dark:text-slate-200 text-xs font-medium transition-colors border-l border-slate-200 dark:border-white/10 flex items-center gap-1.5 shrink-0 disabled:opacity-50"
                    >
                      {isBrowsingFolder && (
                        <Loader2 className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 animate-spin" />
                      )}
                      <span>{t('common.browse')}</span>
                    </button>
                  </div>
                </div>

                {/* Default Format & Quality Presets */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                      {t('settings.defaultFormat')}
                    </label>
                    <select
                      value={defaultMode}
                      onChange={(e) =>
                        setDefaultMode(e.target.value as DownloadMode)
                      }
                      className="w-full bg-slate-50 dark:bg-[#030712]/80 border border-slate-200 dark:border-white/10 rounded-xl px-3 py-2.5 text-xs text-slate-800 dark:text-slate-200 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                    >
                      <option value="mp3">{t('bulkInput.formatMp3')}</option>
                      <option value="video">{t('bulkInput.formatVideo')}</option>
                    </select>
                  </div>

                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                      {t('settings.defaultBitrate')}
                    </label>
                    <select
                      value={defaultAudioBitrate}
                      onChange={(e) =>
                        setDefaultAudioBitrate(e.target.value as AudioBitrate)
                      }
                      className="w-full bg-slate-50 dark:bg-[#030712]/80 border border-slate-200 dark:border-white/10 rounded-xl px-3 py-2.5 text-xs text-slate-800 dark:text-slate-200 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                    >
                      <option value="320">{t('bulkInput.bitrate320')}</option>
                      <option value="192">{t('bulkInput.bitrate192')}</option>
                      <option value="128">{t('bulkInput.bitrate128')}</option>
                      <option value="V0">{t('bulkInput.bitrateV0')}</option>
                      <option value="V2">{t('bulkInput.bitrateV2')}</option>
                    </select>
                  </div>

                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                      {t('settings.defaultQuality')}
                    </label>
                    <select
                      value={defaultVideoQuality}
                      onChange={(e) =>
                        setDefaultVideoQuality(e.target.value as VideoQuality)
                      }
                      className="w-full bg-slate-50 dark:bg-[#030712]/80 border border-slate-200 dark:border-white/10 rounded-xl px-3 py-2.5 text-xs text-slate-800 dark:text-slate-200 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                    >
                      <option value="1080p">{t('bulkInput.res1080p')}</option>
                      <option value="720p">{t('bulkInput.res720p')}</option>
                      <option value="best">{t('bulkInput.resBest')}</option>
                    </select>
                  </div>
                </div>

                {/* Folder Template & Bandwidth Limit */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                      {t('settings.defaultTemplate')}
                    </label>
                    <select
                      value={folderTemplate}
                      onChange={(e) =>
                        setFolderTemplate(
                          e.target.value as FolderOrganizationTemplate
                        )
                      }
                      className="w-full bg-slate-50 dark:bg-[#030712]/80 border border-slate-200 dark:border-white/10 rounded-xl px-3 py-2.5 text-xs text-slate-800 dark:text-slate-200 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                    >
                      <option value="flat">{t('bulkInput.templateFlat')}</option>
                      <option value="by_uploader">{t('bulkInput.templateUploader')}</option>
                      <option value="by_date">{t('bulkInput.templateDate')}</option>
                    </select>
                  </div>

                  <div className="space-y-1.5">
                    <label className="text-xs font-medium text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                      <Gauge className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                      <span>{t('settings.rateLimit')}</span>
                    </label>
                    <input
                      type="number"
                      min="0"
                      step="50"
                      value={rateLimitKbps}
                      onChange={(e) => setRateLimitKbps(e.target.value)}
                      placeholder={t('settings.rateLimitPlaceholder')}
                      className="w-full bg-slate-50 dark:bg-[#030712]/80 border border-slate-200 dark:border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-slate-800 dark:text-slate-200 placeholder-slate-400 dark:placeholder-slate-600 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                    />
                  </div>
                </div>

                {/* Queue Concurrency Slider */}
                <div className="p-3.5 rounded-2xl border border-slate-200 dark:border-white/[0.08] bg-slate-50/70 dark:bg-white/[0.02] space-y-2">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                      {t('settings.maxConcurrent')}
                    </label>
                    <span className="text-xs font-bold font-mono px-2 py-0.5 rounded-md bg-blue-50 dark:bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-500/20">
                      {maxConcurrentDownloads}
                    </span>
                  </div>
                  <input
                    type="range"
                    min="1"
                    max="5"
                    step="1"
                    value={maxConcurrentDownloads}
                    onChange={(e) => setMaxConcurrentDownloads(parseInt(e.target.value, 10))}
                    className="w-full h-1.5 bg-slate-200 dark:bg-slate-700 rounded-lg appearance-none cursor-pointer accent-blue-600"
                  />
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    {t('settings.maxConcurrentHelp')}
                  </p>
                </div>
              </div>
            )}

            {/* Tab 2: Przetwarzanie i Narzędzia */}
            {activeTab === 'processing' && (
              <div className="space-y-4 animate-in fade-in duration-150">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <PillToggleSwitch
                    checked={embedMetadata}
                    onChange={setEmbedMetadata}
                    label={t('settings.embedMetadataLabel')}
                    description="ID3v2 tags & embedded artwork"
                  />
                  <PillToggleSwitch
                    checked={removeSponsors}
                    onChange={setRemoveSponsors}
                    label={t('settings.removeSponsorsLabel')}
                    description="SponsorBlock API"
                  />
                  <PillToggleSwitch
                    checked={normalizeAudio}
                    onChange={setNormalizeAudio}
                    label={t('settings.normalizeAudioLabel')}
                    description="EBU R128 (-14 LUFS)"
                  />
                  <PillToggleSwitch
                    checked={splitChapters}
                    onChange={setSplitChapters}
                    label={t('settings.splitChaptersLabel')}
                    description="Separate chapters into tracks"
                  />
                  <PillToggleSwitch
                    checked={minimizeToTray}
                    onChange={setMinimizeToTray}
                    label={t('settings.minimizeToTrayLabel')}
                    description={t('settings.minimizeToTrayHelp')}
                  />
                  <PillToggleSwitch
                    checked={enableClipboardMonitor}
                    onChange={setEnableClipboardMonitor}
                    label={t('settings.clipboardMonitorLabel')}
                    description={t('settings.clipboardMonitorHelp')}
                  />
                </div>

                {/* Post-Queue Power Action */}
                <div className="p-3.5 rounded-2xl border border-slate-200 dark:border-white/[0.08] bg-slate-50/70 dark:bg-white/[0.02] space-y-1.5">
                  <label className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                    {t('settings.postQueueAction')}
                  </label>
                  <select
                    value={postQueueAction}
                    onChange={(e) => setPostQueueAction(e.target.value)}
                    className="w-full bg-white dark:bg-[#030712]/80 border border-slate-200 dark:border-white/10 rounded-xl px-3 py-2.5 text-xs text-slate-800 dark:text-slate-200 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                  >
                    <option value="none">{t('settings.powerActionNone')}</option>
                    <option value="quit">{t('settings.powerActionQuit')}</option>
                    <option value="sleep">{t('settings.powerActionSleep')}</option>
                    <option value="shutdown">{t('settings.powerActionShutdown')}</option>
                  </select>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    {t('settings.postQueueActionHelp')}
                  </p>
                </div>
              </div>
            )}

            {/* Tab 3: Sieć */}
            {activeTab === 'network' && (
              <div className="space-y-4 animate-in fade-in duration-150">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                    <Globe className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
                    <span>{t('settings.proxyUrl')}</span>
                  </label>
                  <input
                    type="text"
                    value={proxyUrl}
                    onChange={(e) => setProxyUrl(e.target.value)}
                    placeholder={t('settings.proxyPlaceholder')}
                    className="w-full bg-slate-50 dark:bg-[#030712]/80 border border-slate-200 dark:border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-slate-800 dark:text-slate-200 placeholder-slate-400 dark:placeholder-slate-600 focus:outline-none focus:border-blue-500/60 focus:ring-2 focus:ring-blue-500/20 font-mono backdrop-blur-md"
                  />
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    {t('settings.proxyHelp')}
                  </p>
                </div>
              </div>
            )}
          </form>
        </div>

        {/* Modal Footer */}
        <div className="px-6 py-4 border-t border-slate-200 dark:border-white/[0.08] flex items-center justify-between bg-slate-50/50 dark:bg-white/[0.02]">
          <button
            type="button"
            onClick={handleReset}
            disabled={isSaving || isLoading}
            className="flex items-center gap-1.5 px-3.5 py-2 text-xs text-rose-600 dark:text-rose-400 hover:text-rose-700 dark:hover:text-rose-300 hover:bg-rose-50 dark:hover:bg-rose-500/10 border border-rose-200 dark:border-rose-500/20 rounded-xl transition-colors disabled:opacity-40 active:scale-95"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>{t('settings.resetDefaults')}</span>
          </button>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onClose}
              disabled={isSaving}
              className="px-4 py-2 text-xs font-medium text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white glass-pill hover:bg-slate-200 dark:hover:bg-white/[0.08] rounded-xl transition-all"
            >
              {t('common.cancel')}
            </button>
            <button
              type="submit"
              form="settings-form"
              disabled={isSaving || isLoading}
              className="glass-button-glow flex items-center gap-1.5 px-5 py-2 text-xs font-semibold text-white rounded-xl shadow-md transition-all disabled:opacity-40 active:scale-95"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{isSaving ? t('common.saving') : t('settings.saveSettings')}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
