import React, { useEffect, useState } from 'react';
import {
  X,
  Settings,
  Shield,
  Folder,
  Globe,
  Gauge,
  CheckCircle2,
  AlertCircle,
  RotateCcw,
  Save,
} from 'lucide-react';
import { api } from '../services/api';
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

export const SettingsModal: React.FC<SettingsModalProps> = ({
  isOpen,
  onClose,
  onSettingsSaved,
}) => {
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
      setDefaultMode(data.default_mode || 'mp3');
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
    } catch (err: any) {
      setStatusMessage({
        type: 'error',
        text: `Failed to load settings: ${err.message || err}`,
      });
    } finally {
      setIsLoading(false);
    }
  };

  const handleBrowseFolder = async () => {
    try {
      const folder = await api.selectFolder();
      if (folder) {
        setDefaultDownloadDir(folder);
      }
    } catch (err) {
      console.error('Folder selection failed:', err);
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
        default_audio_bitrate: defaultAudioBitrate,
        default_video_quality: defaultVideoQuality,
        rate_limit_kbps: isNaN(parsedRateLimit as number) ? null : parsedRateLimit,
        embed_metadata: embedMetadata,
        normalize_audio: normalizeAudio,
        remove_sponsors: removeSponsors,
        split_chapters: splitChapters,
      });

      setStatusMessage({
        type: 'success',
        text: 'Settings saved & encrypted with Windows DPAPI successfully.',
      });
      if (onSettingsSaved) {
        onSettingsSaved(updated);
      }
    } catch (err: any) {
      setStatusMessage({
        type: 'error',
        text: `Failed saving settings: ${err.message || err}`,
      });
    } finally {
      setIsSaving(false);
    }
  };

  const handleReset = async () => {
    if (
      !window.confirm(
        'Reset all settings to default values? This will clear any saved proxy and preferences.'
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
      setStatusMessage({
        type: 'success',
        text: 'Settings reset to factory defaults.',
      });
      if (onSettingsSaved) {
        onSettingsSaved(defs);
      }
    } catch (err: any) {
      setStatusMessage({
        type: 'error',
        text: `Reset failed: ${err.message || err}`,
      });
    } finally {
      setIsSaving(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#030712]/80 backdrop-blur-xl animate-in fade-in duration-200">
      <div className="glass-panel rounded-3xl w-full max-w-2xl max-h-[90vh] flex flex-col shadow-2xl overflow-hidden border border-white/10 relative">
        {/* Subtle Specular Rim */}
        <div className="absolute top-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-white/20 to-transparent pointer-events-none" />

        {/* Modal Header */}
        <div className="px-6 py-4 border-b border-white/[0.08] flex items-center justify-between bg-white/[0.02]">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-blue-600/20 to-violet-600/20 text-blue-400 border border-blue-500/25 flex items-center justify-center shadow-inner">
              <Settings className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-white tracking-tight">
                Application Preferences & Security
              </h2>
              <p className="text-xs text-slate-400 flex items-center gap-1.5 mt-0.5">
                <Shield className="w-3.5 h-3.5 text-emerald-400" />
                <span>Encrypted at rest with Windows DPAPI (OWASP ASVS V6 & V8)</span>
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-white p-1.5 rounded-xl glass-pill hover:bg-white/[0.08] transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Modal Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6 text-sm">
          {statusMessage && (
            <div
              className={`p-3 rounded-xl border flex items-center gap-2.5 text-xs font-medium ${
                statusMessage.type === 'success'
                  ? 'bg-emerald-950/40 border-emerald-800/50 text-emerald-300'
                  : 'bg-rose-950/40 border-rose-800/50 text-rose-300'
              }`}
            >
              {statusMessage.type === 'success' ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              ) : (
                <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
              )}
              <span>{statusMessage.text}</span>
            </div>
          )}

          <form onSubmit={handleSave} id="settings-form" className="space-y-5">
            {/* Proxy URL Configuration */}
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300 flex items-center gap-1.5">
                <Globe className="w-3.5 h-3.5 text-indigo-400" />
                <span>Proxy URL (HTTP / HTTPS / SOCKS5)</span>
              </label>
              <input
                type="text"
                value={proxyUrl}
                onChange={(e) => setProxyUrl(e.target.value)}
                placeholder="e.g. http://127.0.0.1:8080 or socks5://127.0.0.1:1080"
                className="w-full bg-[#030712]/80 border border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-slate-200 placeholder-slate-600 focus:outline-none focus:border-blue-500/60 focus:ring-2 focus:ring-blue-500/20 font-mono backdrop-blur-md"
              />
              <p className="text-[11px] text-slate-500">
                Used by yt-dlp to route video queries and bypass geographical region locks.
                Proxy credentials are cryptographically protected using Windows CryptProtectData.
              </p>
            </div>

            {/* Default Download Directory */}
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300 flex items-center gap-1.5">
                <Folder className="w-3.5 h-3.5 text-blue-400" />
                <span>Default Download Directory</span>
              </label>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={defaultDownloadDir}
                  onChange={(e) => setDefaultDownloadDir(e.target.value)}
                  placeholder="Defaults to user Downloads/YouTube folder"
                  className="flex-1 bg-[#030712]/80 border border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-slate-200 placeholder-slate-600 focus:outline-none focus:border-blue-500/60 focus:ring-2 focus:ring-blue-500/20 font-mono backdrop-blur-md"
                />
                <button
                  type="button"
                  onClick={handleBrowseFolder}
                  className="px-3.5 py-2.5 glass-pill hover:bg-white/[0.08] text-slate-200 text-xs font-medium rounded-xl transition-all"
                >
                  Browse...
                </button>
              </div>
            </div>

            {/* Folder Organization Template & Throttling */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300">
                  Subfolder Organization
                </label>
                <select
                  value={folderTemplate}
                  onChange={(e) =>
                    setFolderTemplate(
                      e.target.value as FolderOrganizationTemplate
                    )
                  }
                  className="w-full bg-[#030712]/80 border border-white/10 rounded-xl px-3 py-2.5 text-xs text-slate-200 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                >
                  <option value="flat">Flat (All files in target directory)</option>
                  <option value="by_uploader">By Uploader / Channel Name</option>
                  <option value="by_date">By Upload Month (YYYY-MM)</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300 flex items-center gap-1.5">
                  <Gauge className="w-3.5 h-3.5 text-blue-400" />
                  <span>Bandwidth Limit (KB/s)</span>
                </label>
                <input
                  type="number"
                  min="0"
                  step="50"
                  value={rateLimitKbps}
                  onChange={(e) => setRateLimitKbps(e.target.value)}
                  placeholder="Unlimited"
                  className="w-full bg-[#030712]/80 border border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-slate-200 placeholder-slate-600 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                />
              </div>
            </div>

            {/* Default Format & Quality Presets */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300">
                  Default Mode
                </label>
                <select
                  value={defaultMode}
                  onChange={(e) =>
                    setDefaultMode(e.target.value as DownloadMode)
                  }
                  className="w-full bg-[#030712]/80 border border-white/10 rounded-xl px-3 py-2.5 text-xs text-slate-200 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                >
                  <option value="mp3">Compressed MP3 Audio</option>
                  <option value="video">MP4 High Quality Video</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300">
                  Default MP3 Bitrate
                </label>
                <select
                  value={defaultAudioBitrate}
                  onChange={(e) =>
                    setDefaultAudioBitrate(e.target.value as AudioBitrate)
                  }
                  className="w-full bg-[#030712]/80 border border-white/10 rounded-xl px-3 py-2.5 text-xs text-slate-200 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                >
                  <option value="320">320 kbps (High Quality CBR)</option>
                  <option value="192">192 kbps (Standard CBR)</option>
                  <option value="128">128 kbps (Compact CBR)</option>
                  <option value="V0">V0 (~245 kbps Transparent VBR)</option>
                  <option value="V2">V2 (~190 kbps Efficient VBR)</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300">
                  Default Video Quality
                </label>
                <select
                  value={defaultVideoQuality}
                  onChange={(e) =>
                    setDefaultVideoQuality(e.target.value as VideoQuality)
                  }
                  className="w-full bg-[#030712]/80 border border-white/10 rounded-xl px-3 py-2.5 text-xs text-slate-200 focus:outline-none focus:border-blue-500/60 backdrop-blur-md"
                >
                  <option value="1080p">1080p Full HD</option>
                  <option value="720p">720p HD</option>
                  <option value="best">Best Available (4K/Source)</option>
                </select>
              </div>
            </div>

            {/* Audio & Processing Toggles */}
            <div className="border border-white/[0.06] rounded-2xl p-4 bg-white/[0.015] backdrop-blur-md space-y-3">
              <h4 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                Audio Processing & Metadata Defaults
              </h4>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs text-slate-300">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={embedMetadata}
                    onChange={(e) => setEmbedMetadata(e.target.checked)}
                    className="w-4 h-4 rounded bg-[#030712] border-white/20 text-blue-600 focus:ring-0"
                  />
                  <span>Embed ID3v2 Tags & Cover Art</span>
                </label>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={normalizeAudio}
                    onChange={(e) => setNormalizeAudio(e.target.checked)}
                    className="w-4 h-4 rounded bg-[#030712] border-white/20 text-blue-600 focus:ring-0"
                  />
                  <span>EBU R128 Loudness Normalization</span>
                </label>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={removeSponsors}
                    onChange={(e) => setRemoveSponsors(e.target.checked)}
                    className="w-4 h-4 rounded bg-[#030712] border-white/20 text-blue-600 focus:ring-0"
                  />
                  <span>Remove Non-Music / Sponsor Segments</span>
                </label>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={splitChapters}
                    onChange={(e) => setSplitChapters(e.target.checked)}
                    className="w-4 h-4 rounded bg-[#030712] border-white/20 text-blue-600 focus:ring-0"
                  />
                  <span>Split Video Chapters into Tracks</span>
                </label>
              </div>
            </div>
          </form>
        </div>

        {/* Modal Footer */}
        <div className="px-6 py-4 border-t border-white/[0.08] flex items-center justify-between bg-white/[0.02]">
          <button
            type="button"
            onClick={handleReset}
            disabled={isSaving || isLoading}
            className="flex items-center gap-1.5 px-3.5 py-2 text-xs text-rose-400 hover:text-rose-300 hover:bg-rose-500/10 border border-rose-500/20 rounded-xl transition-colors disabled:opacity-40 active:scale-95"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset Defaults</span>
          </button>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onClose}
              disabled={isSaving}
              className="px-4 py-2 text-xs font-medium text-slate-400 hover:text-white glass-pill hover:bg-white/[0.08] rounded-xl transition-all"
            >
              Cancel
            </button>
            <button
              type="submit"
              form="settings-form"
              disabled={isSaving || isLoading}
              className="glass-button-glow flex items-center gap-1.5 px-5 py-2 text-xs font-semibold text-white rounded-xl shadow-lg transition-all disabled:opacity-40 active:scale-95"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{isSaving ? 'Saving...' : 'Save Settings'}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
