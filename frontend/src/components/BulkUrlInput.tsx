import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Download,
  Folder,
  Loader2,
  Music,
  Video,
  Wand2,
  CheckCircle2,
  AlertCircle,
  Sparkles,
  HardDrive,
  UploadCloud,
  Gauge,
  FolderTree,
  Filter,
  ArrowRight,
  SlidersHorizontal,
  Power,
  AlertTriangle,
  X,
} from 'lucide-react';
import { api } from '../services/api';
import { useTranslation } from '../hooks/useTranslation';
import { UrlInputBar, isValidTimeInput } from './UrlInputBar';
import {
  AudioBitrate,
  DiskSpaceResponse,
  DownloadMode,
  FolderOrganizationTemplate,
  VideoQuality,
  HistoryRecord,
} from '../types';

interface BulkUrlInputProps {
  onDownloadAll: (
    rawText: string,
    mode: DownloadMode,
    quality: string,
    outputDir?: string,
    options?: {
      embed_metadata?: boolean;
      normalize_audio?: boolean;
      remove_sponsors?: boolean;
      split_chapters?: boolean;
      embed_chapters?: boolean;
      start_time?: string | null;
      end_time?: string | null;
      folder_template?: FolderOrganizationTemplate;
      rate_limit_kbps?: number | null;
    }
  ) => Promise<void>;
  isSubmitting?: boolean;
  externalUrl?: string | null;
  onClearExternalUrl?: () => void;
}

export const BulkUrlInput: React.FC<BulkUrlInputProps> = ({
  onDownloadAll,
  isSubmitting = false,
  externalUrl = null,
  onClearExternalUrl,
}) => {
  const { t } = useTranslation();

  const [inputText, setInputText] = useState<string>('');
  const [cleanedUrls, setCleanedUrls] = useState<string[]>([]);
  const [alreadyDownloadedUrls, setAlreadyDownloadedUrls] = useState<string[]>([]);
  const [isCleaning, setIsCleaning] = useState<boolean>(false);
  const [mode, setMode] = useState<DownloadMode>('mp3');
  const [videoQuality, setVideoQuality] = useState<VideoQuality>('1080p');
  const [audioBitrate, setAudioBitrate] = useState<AudioBitrate>('320');
  const [outputFolder, setOutputFolder] = useState<string>('');
  const [isSelectingFolder, setIsSelectingFolder] = useState<boolean>(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  // Audio, Metadata & Workflow Toggles
  const [embedMetadata, setEmbedMetadata] = useState<boolean>(true);
  const [normalizeAudio, setNormalizeAudio] = useState<boolean>(false);
  const [removeSponsors, setRemoveSponsors] = useState<boolean>(false);
  const [splitChapters, setSplitChapters] = useState<boolean>(false);
  const [startTime, setStartTime] = useState<string>('');
  const [endTime, setEndTime] = useState<string>('');
  const [folderTemplate, setFolderTemplate] = useState<FolderOrganizationTemplate>('flat');
  const [bandwidthLimit, setBandwidthLimit] = useState<number | null>(null);
  const [postQueueAction, setPostQueueAction] = useState<string>('none');
  const [showAdvanced, setShowAdvanced] = useState<boolean>(false);
  const [duplicateWarning, setDuplicateWarning] = useState<HistoryRecord | null>(null);

  // Disk Space Guard
  const [diskSpace, setDiskSpace] = useState<DiskSpaceResponse | null>(null);

  // Drag and Drop state
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const fetchDiskSpace = useCallback(async (folderPath?: string) => {
    try {
      const res = await api.getDiskSpace(folderPath || undefined);
      setDiskSpace(res);
    } catch (err) {
      console.warn('Failed querying disk space:', err);
      setDiskSpace(null);
    }
  }, []);

  useEffect(() => {
    fetchDiskSpace(outputFolder);
  }, [outputFolder, fetchDiskSpace]);

  // Load user settings on application launch
  useEffect(() => {
    let isMounted = true;
    const loadDefaultSettings = async () => {
      try {
        const s = await api.getSettings();
        if (!isMounted) return;
        const fmt = String(s.default_mode || s.default_format || '').toLowerCase();
        if (fmt === 'video' || fmt === 'mp4') {
          setMode('video');
        } else if (fmt === 'mp3' || fmt === 'audio') {
          setMode('mp3');
        }
        if (s.default_download_dir) {
          setOutputFolder(s.default_download_dir);
        }
        if (s.default_video_quality) {
          setVideoQuality(s.default_video_quality);
        }
        if (s.default_audio_bitrate) {
          setAudioBitrate(s.default_audio_bitrate);
        }
        if (s.folder_template) {
          setFolderTemplate(s.folder_template);
        }
        if (s.embed_metadata !== undefined) {
          setEmbedMetadata(s.embed_metadata);
        }
        if (s.normalize_audio !== undefined) {
          setNormalizeAudio(s.normalize_audio);
        }
        if (s.remove_sponsors !== undefined) {
          setRemoveSponsors(s.remove_sponsors);
        }
        if (s.split_chapters !== undefined) {
          setSplitChapters(s.split_chapters);
        }
        if (s.post_queue_action) {
          setPostQueueAction(s.post_queue_action);
        }
      } catch (err) {
        console.debug('Failed loading initial settings in BulkUrlInput:', err);
      }
    };
    loadDefaultSettings();
    return () => {
      isMounted = false;
    };
  }, []);

  /**
   * Execute URL extraction, sanitization, and duplicate detection via backend API.
   */
  const cleanInputText = async (text: string) => {
    if (!text.trim()) {
      setCleanedUrls([]);
      setAlreadyDownloadedUrls([]);
      setStatusMessage(null);
      return;
    }

    setIsCleaning(true);
    try {
      const res = await api.sanitizeUrls(text);
      setCleanedUrls(res.valid_urls);
      const duplicates = res.already_downloaded_urls || [];
      setAlreadyDownloadedUrls(duplicates);

      if (res.valid_urls.length > 0) {
        setInputText(res.valid_urls.join('\n'));
        const parts: string[] = [
          t('bulkInput.extractedCount', { count: res.valid_urls.length }),
        ];
        if (res.discarded_count > 0) {
          parts.push(t('bulkInput.discardedCount', { count: res.discarded_count }));
        }
        if (duplicates.length > 0) {
          parts.push(t('bulkInput.duplicateCount', { count: duplicates.length }));
        }
        setStatusMessage(parts.join(' • '));
      } else {
        setStatusMessage(t('bulkInput.noLinksFound'));
      }
    } catch (err) {
      console.error('Failed to clean links:', err);
    } finally {
      setIsCleaning(false);
    }
  };

  // Automatically insert detected external URL (e.g. from clipboard auto-detection)
  useEffect(() => {
    if (externalUrl && externalUrl.trim()) {
      const urlToAdd = externalUrl.trim();
      setInputText((prev) => {
        const trimmed = prev.trim();
        const combined = trimmed ? `${trimmed}\n${urlToAdd}` : urlToAdd;
        cleanInputText(combined);
        return combined;
      });
      if (onClearExternalUrl) {
        onClearExternalUrl();
      }
    }
  }, [externalUrl, onClearExternalUrl]);

  /**
   * Automatic clean on clipboard paste.
   */
  const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const pastedText = e.clipboardData.getData('text');
    if (pastedText) {
      setTimeout(() => {
        const target = e.target as HTMLTextAreaElement;
        cleanInputText(target.value);
      }, 50);
    }
  };

  /**
   * Drag and drop handlers for .txt, .csv, and .md files.
   */
  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  };

  const handleDrop = async (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);

    const files = e.dataTransfer.files;
    if (files && files.length > 0) {
      const file = files[0];
      try {
        const text = await file.text();
        await cleanInputText(text);
      } catch (err) {
        console.error('Failed reading dropped file:', err);
      }
    }
  };

  const handleFileInputChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (files && files.length > 0) {
      const file = files[0];
      try {
        const text = await file.text();
        await cleanInputText(text);
      } catch (err) {
        console.error('Failed reading imported file:', err);
      }
      e.target.value = '';
    }
  };

  /**
   * Filter out already downloaded duplicates from the current input.
   */
  const handleSkipDuplicates = () => {
    if (alreadyDownloadedUrls.length === 0) return;
    const duplicateSet = new Set(alreadyDownloadedUrls);
    const filtered = cleanedUrls.filter((url) => !duplicateSet.has(url));
    setCleanedUrls(filtered);
    setInputText(filtered.join('\n'));
    setAlreadyDownloadedUrls([]);
    setStatusMessage(
      t('bulkInput.remainingAfterFilter', {
        count: filtered.length,
        removed: duplicateSet.size,
      })
    );
  };

  /**
   * Native Folder Dialog selector with REST fallback.
   */
  const handleSelectFolder = async () => {
    setIsSelectingFolder(true);
    try {
      const selected = await api.selectFolder(outputFolder || undefined);
      if (selected) {
        setOutputFolder(selected);
      }
    } catch (err) {
      console.error('Folder selection failed:', err);
    } finally {
      setIsSelectingFolder(false);
    }
  };

  /**
   * Submit download batch.
   */
  const hasCustomTimeRange = Boolean(startTime.trim() || endTime.trim());
  const isTimeRangeValid = isValidTimeInput(startTime) && isValidTimeInput(endTime);

  const executeDownload = async () => {
    const textToSubmit = inputText.trim();
    if (!textToSubmit || !isTimeRangeValid) return;

    const quality = mode === 'mp3' ? audioBitrate : videoQuality;
    await onDownloadAll(textToSubmit, mode, quality, outputFolder || undefined, {
      embed_metadata: embedMetadata,
      normalize_audio: normalizeAudio,
      remove_sponsors: removeSponsors,
      split_chapters: hasCustomTimeRange ? false : splitChapters,
      embed_chapters: true,
      start_time: startTime.trim() || null,
      end_time: endTime.trim() || null,
      folder_template: folderTemplate,
      rate_limit_kbps: bandwidthLimit,
    });
    setInputText('');
    setCleanedUrls([]);
    setAlreadyDownloadedUrls([]);
    setStatusMessage(null);
    setDuplicateWarning(null);
    setStartTime('');
    setEndTime('');
  };

  const handleDownload = async () => {
    const textToSubmit = inputText.trim();
    if (!textToSubmit || !isTimeRangeValid) return;

    // Check duplicate if not already confirmed
    if (!duplicateWarning) {
      try {
        const match = textToSubmit.match(/https?:\/\/[^\s]+/);
        if (match) {
          const checkRes = await api.checkDuplicate(match[0]);
          if (checkRes.is_duplicate && checkRes.existing) {
            setDuplicateWarning(checkRes.existing);
            return;
          }
        }
      } catch (err) {
        console.debug('Duplicate check note:', err);
      }
    }

    await executeDownload();
  };

  const hasValidUrls = cleanedUrls.length > 0 || inputText.trim().length > 0;

  return (
    <div className="glass-panel rounded-3xl p-6 sm:p-8 shadow-xl relative overflow-hidden transition-all duration-300 space-y-6">
      {/* Subtle Specular Rim Light */}
      <div className="absolute top-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-slate-400/20 dark:via-white/20 to-transparent pointer-events-none" />

      {/* Card Header & Fast Actions */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-xl bg-blue-50 dark:bg-gradient-to-tr dark:from-blue-600/20 dark:to-violet-600/20 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-500/20 shadow-inner">
            <Sparkles className="w-5 h-5 text-blue-600 dark:text-blue-400" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-white tracking-tight flex items-center gap-2">
              <span>{t('bulkInput.cardTitle')}</span>
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              {t('bulkInput.cardSubtitle')}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept=".txt,.csv,.md,text/plain"
            onChange={handleFileInputChange}
            className="hidden"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="glass-pill inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white rounded-xl transition-all duration-200 active:scale-95"
            title={t('bulkInput.importFile')}
          >
            <UploadCloud className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
            <span>{t('bulkInput.importFile')}</span>
          </button>

          <button
            type="button"
            onClick={() => cleanInputText(inputText)}
            disabled={!inputText.trim() || isCleaning}
            className="glass-pill inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white rounded-xl transition-all duration-200 disabled:opacity-40 disabled:cursor-not-allowed active:scale-95"
          >
            <Wand2 className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
            <span>{isCleaning ? t('bulkInput.cleaning') : t('bulkInput.cleanLinks')}</span>
          </button>
        </div>
      </div>

      {/* Main Drag-and-Drop Area & Textarea */}
      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={`relative rounded-2xl transition-all ${
          isDragging ? 'ring-2 ring-blue-500 bg-blue-500/10' : ''
        }`}
      >
        <textarea
          value={inputText}
          onChange={(e) => {
            setInputText(e.target.value);
            if (!e.target.value.trim()) {
              setCleanedUrls([]);
              setAlreadyDownloadedUrls([]);
              setStatusMessage(null);
            }
          }}
          onPaste={handlePaste}
          rows={5}
          placeholder={t('bulkInput.placeholder')}
          className="w-full bg-slate-50/70 dark:bg-[#030712]/70 border border-slate-200 dark:border-white/[0.08] focus:border-blue-500/60 focus:ring-4 focus:ring-blue-500/10 rounded-2xl p-4 text-xs sm:text-sm font-mono text-slate-900 dark:text-slate-200 placeholder-slate-400 dark:placeholder-slate-600 focus:outline-none transition-all duration-200 resize-y shadow-inner backdrop-blur-md"
        />

        {/* Drag Overlay */}
        {isDragging && (
          <div className="absolute inset-0 bg-white/95 dark:bg-[#030712]/95 border-2 border-dashed border-blue-500 rounded-2xl flex flex-col items-center justify-center pointer-events-none z-10 backdrop-blur-md">
            <UploadCloud className="w-10 h-10 text-blue-600 dark:text-blue-400 animate-bounce mb-2" />
            <p className="text-sm font-semibold text-slate-900 dark:text-white">{t('bulkInput.dropTitle')}</p>
            <p className="text-xs text-slate-500 dark:text-slate-400">{t('bulkInput.dropSubtitle')}</p>
          </div>
        )}

        {/* Live Status Badge & Skip Duplicates Action */}
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
          {statusMessage && (
            <div className="flex items-center gap-2">
              {cleanedUrls.length > 0 ? (
                <span className="inline-flex items-center gap-1.5 text-emerald-700 dark:text-emerald-300 font-medium bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-200 dark:border-emerald-500/25 px-3 py-1 rounded-full">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                  <span>{statusMessage}</span>
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-amber-700 dark:text-amber-300 font-medium bg-amber-50 dark:bg-amber-500/10 border border-amber-200 dark:border-amber-500/25 px-3 py-1 rounded-full">
                  <AlertCircle className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" />
                  <span>{statusMessage}</span>
                </span>
              )}
            </div>
          )}

          {alreadyDownloadedUrls.length > 0 && (
            <button
              type="button"
              onClick={handleSkipDuplicates}
              className="inline-flex items-center gap-1.5 px-3 py-1 text-xs font-medium bg-amber-50 dark:bg-amber-500/15 hover:bg-amber-100 dark:hover:bg-amber-500/25 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-500/30 rounded-full transition-all"
            >
              <Filter className="w-3.5 h-3.5" />
              <span>{t('bulkInput.skipDuplicates', { count: alreadyDownloadedUrls.length })}</span>
            </button>
          )}
        </div>

        {/* Duplicate URL Confirmation Banner */}
        {duplicateWarning && (
          <div className="p-3 sm:p-3.5 rounded-2xl border border-amber-500/40 bg-amber-500/10 dark:bg-amber-950/30 backdrop-blur-md flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 text-amber-900 dark:text-amber-200 animate-in fade-in slide-in-from-top-2 duration-200">
            <div className="flex items-center gap-2.5 min-w-0">
              <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0" />
              <div className="text-xs min-w-0">
                <p className="font-semibold">{t('duplicate.warningTitle')}</p>
                <p className="text-amber-800/80 dark:text-amber-300/80 truncate max-w-md">
                  {duplicateWarning.title || duplicateWarning.url} • {duplicateWarning.downloaded_at} ({duplicateWarning.format.toUpperCase()})
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0 self-end sm:self-auto">
              {duplicateWarning.file_path && duplicateWarning.file_exists && (
                <button
                  type="button"
                  onClick={() => api.openFolder(duplicateWarning.file_path, true)}
                  className="px-2.5 py-1 text-xs font-medium rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-900 dark:text-amber-100 transition-colors"
                >
                  {t('duplicate.showExisting')}
                </button>
              )}
              <button
                type="button"
                onClick={executeDownload}
                className="px-3 py-1 text-xs font-semibold rounded-lg bg-amber-600 hover:bg-amber-700 text-white shadow-sm transition-colors"
              >
                {t('duplicate.downloadAnyway')}
              </button>
              <button
                type="button"
                onClick={() => setDuplicateWarning(null)}
                className="p-1 text-amber-700 hover:text-amber-900 dark:text-amber-400 dark:hover:text-amber-200 rounded-lg"
                title={t('duplicate.dismiss')}
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>
        )}

        {/* Quick URL Metadata Preview & Trim/Chapter Controls */}
        <UrlInputBar
          url={inputText}
          onDownload={handleDownload}
          startTime={startTime}
          endTime={endTime}
          onStartTimeChange={setStartTime}
          onEndTimeChange={setEndTime}
          splitChapters={splitChapters}
          onSplitChaptersChange={setSplitChapters}
        />
      </div>

      {/* Primary Format & Quality Controls */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-end gap-3 pt-1">
        {/* Output Format Switcher */}
        <div className="w-full sm:w-48 shrink-0">
          <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
            {t('bulkInput.outputFormat')}
          </label>
          <div className="h-10 grid grid-cols-2 gap-1 bg-slate-100 dark:bg-[#030712]/70 p-1 rounded-xl border border-slate-200 dark:border-white/[0.08] backdrop-blur-md shadow-inner">
            <button
              type="button"
              onClick={() => setMode('mp3')}
              className={`h-full flex items-center justify-center gap-1.5 px-3 rounded-lg text-xs font-medium transition-all duration-200 ${
                mode === 'mp3'
                  ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-md'
                  : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <Music className="w-3.5 h-3.5" />
              <span>{t('bulkInput.formatMp3')}</span>
            </button>
            <button
              type="button"
              onClick={() => setMode('video')}
              className={`h-full flex items-center justify-center gap-1.5 px-3 rounded-lg text-xs font-medium transition-all duration-200 ${
                mode === 'video'
                  ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-md'
                  : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <Video className="w-3.5 h-3.5" />
              <span>{t('bulkInput.formatVideo')}</span>
            </button>
          </div>
        </div>

        {/* Quality / Bitrate Selector */}
        <div className="w-full sm:w-56 lg:w-64 shrink-0">
          <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
            {mode === 'mp3' ? t('bulkInput.qualityMp3') : t('bulkInput.qualityVideo')}
          </label>
          {mode === 'mp3' ? (
            <select
              value={audioBitrate}
              onChange={(e) => setAudioBitrate(e.target.value as AudioBitrate)}
              className="h-10 w-full bg-white dark:bg-[#030712]/80 border border-slate-200 dark:border-white/[0.08] text-slate-800 dark:text-slate-200 text-xs rounded-xl px-3 focus:outline-none focus:border-blue-500/60 focus:ring-2 focus:ring-blue-500/20 backdrop-blur-md cursor-pointer"
            >
              <option value="320">{t('bulkInput.bitrate320')}</option>
              <option value="192">{t('bulkInput.bitrate192')}</option>
              <option value="128">{t('bulkInput.bitrate128')}</option>
              <option value="V0">{t('bulkInput.bitrateV0')}</option>
              <option value="V2">{t('bulkInput.bitrateV2')}</option>
            </select>
          ) : (
            <select
              value={videoQuality}
              onChange={(e) => setVideoQuality(e.target.value as VideoQuality)}
              className="h-10 w-full bg-white dark:bg-[#030712]/80 border border-slate-200 dark:border-white/[0.08] text-slate-800 dark:text-slate-200 text-xs rounded-xl px-3 focus:outline-none focus:border-blue-500/60 focus:ring-2 focus:ring-blue-500/20 backdrop-blur-md cursor-pointer"
            >
              <option value="best">{t('bulkInput.resBest')}</option>
              <option value="1080p">{t('bulkInput.res1080p')}</option>
              <option value="720p">{t('bulkInput.res720p')}</option>
            </select>
          )}
        </div>

        {/* Download Location */}
        <div className="w-full flex-1 min-w-[200px]">
          <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
            {t('bulkInput.destinationFolder')}
          </label>
          <div className="flex gap-2">
            <input
              type="text"
              value={outputFolder}
              onChange={(e) => setOutputFolder(e.target.value)}
              placeholder={t('bulkInput.defaultFolder')}
              className="h-10 w-full bg-white dark:bg-[#030712]/80 border border-slate-200 dark:border-white/[0.08] text-slate-800 dark:text-slate-200 text-xs rounded-xl px-3 truncate focus:outline-none focus:border-blue-500/60 focus:ring-2 focus:ring-blue-500/20 backdrop-blur-md font-mono"
            />
            <button
              type="button"
              onClick={handleSelectFolder}
              disabled={isSelectingFolder}
              title={t('bulkInput.folderDialogTooltip')}
              className={`h-10 w-10 glass-pill hover:bg-slate-200 dark:hover:bg-white/[0.08] text-slate-700 dark:text-slate-200 rounded-xl transition-all duration-200 flex items-center justify-center shrink-0 active:scale-95 disabled:opacity-60 ${
                isSelectingFolder ? 'ring-2 ring-blue-500/50 bg-blue-500/10 cursor-wait' : ''
              }`}
            >
              {isSelectingFolder ? (
                <Loader2 className="w-4 h-4 text-blue-600 dark:text-blue-400 animate-spin" />
              ) : (
                <Folder className="w-4 h-4 text-blue-600 dark:text-blue-400" />
              )}
            </button>
          </div>
        </div>

        {/* Action Button */}
        <div className="w-full sm:w-auto shrink-0">
          <button
            type="button"
            onClick={handleDownload}
            disabled={!hasValidUrls || isSubmitting}
            className="h-10 glass-button-glow w-full sm:w-auto px-5 text-white text-xs font-semibold rounded-xl transition-all duration-300 flex items-center justify-center gap-2 tracking-wide disabled:opacity-40 disabled:cursor-not-allowed disabled:shadow-none active:scale-[0.98] whitespace-nowrap"
          >
            <Download className="w-4 h-4" />
            <span>{isSubmitting ? t('bulkInput.starting') : t('bulkInput.downloadAll')}</span>
            <ArrowRight className="w-3.5 h-3.5 opacity-80" />
          </button>
        </div>
      </div>

      {/* Advanced Settings Toggle & Drawer */}
      <div className="pt-2 border-t border-slate-200 dark:border-white/[0.06]">
        <button
          type="button"
          onClick={() => setShowAdvanced(!showAdvanced)}
          className="text-xs font-medium text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white flex items-center gap-1.5 transition-colors py-1"
        >
          <SlidersHorizontal className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
          <span>{showAdvanced ? t('bulkInput.hideAdvanced') : t('bulkInput.showAdvanced')}</span>
        </button>

        {showAdvanced && (
          <div className="mt-3 p-4 rounded-2xl border border-slate-200 dark:border-white/[0.06] bg-slate-50/50 dark:bg-white/[0.015] backdrop-blur-md space-y-4 animate-in fade-in duration-200">
            {/* Subfolders, Throttling & Post-Queue System Actions */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5 flex items-center gap-1.5">
                  <FolderTree className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                  <span>{t('bulkInput.subfolderTemplate')}</span>
                </label>
                <select
                  value={folderTemplate}
                  onChange={(e) => setFolderTemplate(e.target.value as FolderOrganizationTemplate)}
                  className="w-full bg-white dark:bg-[#030712]/80 border border-slate-200 dark:border-white/[0.08] text-slate-800 dark:text-slate-200 text-xs rounded-xl p-2.5 focus:outline-none focus:border-blue-500/60"
                >
                  <option value="flat">{t('bulkInput.templateFlat')}</option>
                  <option value="by_uploader">{t('bulkInput.templateUploader')}</option>
                  <option value="by_date">{t('bulkInput.templateDate')}</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5 flex items-center gap-1.5">
                  <Gauge className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                  <span>{t('bulkInput.bandwidthCap')}</span>
                </label>
                <select
                  value={bandwidthLimit !== null ? bandwidthLimit.toString() : 'unlimited'}
                  onChange={async (e) => {
                    const val = e.target.value === 'unlimited' ? null : parseInt(e.target.value, 10);
                    setBandwidthLimit(val);
                    try {
                      await api.updateBandwidthLimit(val);
                    } catch (err) {
                      console.warn('Failed updating bandwidth cap:', err);
                    }
                  }}
                  className="w-full bg-white dark:bg-[#030712]/80 border border-slate-200 dark:border-white/[0.08] text-slate-800 dark:text-slate-200 text-xs rounded-xl p-2.5 focus:outline-none focus:border-blue-500/60"
                >
                  <option value="unlimited">{t('bulkInput.unlimitedBandwidth')}</option>
                  <option value="10240">{t('bulkInput.limit10MB')}</option>
                  <option value="5120">{t('bulkInput.limit5MB')}</option>
                  <option value="2048">{t('bulkInput.limit2MB')}</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5 flex items-center gap-1.5">
                  <Power className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                  <span>{t('settings.postQueueAction')}</span>
                </label>
                <select
                  value={postQueueAction}
                  onChange={async (e) => {
                    const act = e.target.value;
                    setPostQueueAction(act);
                    try {
                      await api.setPowerAction(act);
                    } catch (err) {
                      console.warn('Failed updating power action:', err);
                    }
                  }}
                  className="w-full bg-white dark:bg-[#030712]/80 border border-slate-200 dark:border-white/[0.08] text-slate-800 dark:text-slate-200 text-xs rounded-xl p-2.5 focus:outline-none focus:border-blue-500/60"
                >
                  <option value="none">{t('settings.powerActionNone')}</option>
                  <option value="quit">{t('settings.powerActionQuit')}</option>
                  <option value="sleep">{t('settings.powerActionSleep')}</option>
                  <option value="shutdown">{t('settings.powerActionShutdown')}</option>
                </select>
              </div>
            </div>

            {/* Checkbox Toggles */}
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 text-xs text-slate-700 dark:text-slate-300 pt-1">
              <label className="flex items-center gap-2 cursor-pointer select-none hover:text-slate-900 dark:hover:text-white transition-colors">
                <input
                  type="checkbox"
                  checked={embedMetadata}
                  onChange={(e) => setEmbedMetadata(e.target.checked)}
                  className="w-4 h-4 rounded border-slate-300 dark:border-white/20 text-blue-600 focus:ring-0"
                />
                <span>{t('bulkInput.embedMetadata')}</span>
              </label>

              <label
                className={`flex items-center gap-2 cursor-pointer select-none transition-colors ${
                  mode === 'mp3' ? 'hover:text-slate-900 dark:hover:text-white' : 'opacity-40 cursor-not-allowed'
                }`}
                title={mode !== 'mp3' ? t('bulkInput.normalizeHint') : undefined}
              >
                <input
                  type="checkbox"
                  checked={normalizeAudio}
                  disabled={mode !== 'mp3'}
                  onChange={(e) => setNormalizeAudio(e.target.checked)}
                  className="w-4 h-4 rounded border-slate-300 dark:border-white/20 text-blue-600 focus:ring-0 disabled:opacity-40"
                />
                <span>{t('bulkInput.normalizeAudio')}</span>
              </label>

              <label className="flex items-center gap-2 cursor-pointer select-none hover:text-slate-900 dark:hover:text-white transition-colors">
                <input
                  type="checkbox"
                  checked={removeSponsors}
                  onChange={(e) => setRemoveSponsors(e.target.checked)}
                  className="w-4 h-4 rounded border-slate-300 dark:border-white/20 text-blue-600 focus:ring-0"
                />
                <span>{t('bulkInput.removeSponsors')}</span>
              </label>

              <label
                className={`flex items-center gap-2 select-none transition-colors ${
                  hasCustomTimeRange
                    ? 'opacity-40 cursor-not-allowed'
                    : 'cursor-pointer hover:text-slate-900 dark:hover:text-white'
                }`}
                title={hasCustomTimeRange ? t('bulkInput.splitDisabledHint') : undefined}
              >
                <input
                  type="checkbox"
                  checked={hasCustomTimeRange ? false : splitChapters}
                  disabled={hasCustomTimeRange}
                  onChange={(e) => setSplitChapters(e.target.checked)}
                  className="w-4 h-4 rounded border-slate-300 dark:border-white/20 text-blue-600 focus:ring-0 disabled:opacity-40"
                />
                <span>{t('bulkInput.splitChapters')}</span>
              </label>
            </div>
          </div>
        )}
      </div>

      {/* Disk Space & Security Footnote */}
      {diskSpace && (
        <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400 pt-1">
          <div
            className={`flex items-center gap-2 px-3 py-1 rounded-full border ${
              diskSpace.free_mb < 500
                ? 'bg-rose-50 dark:bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/30'
                : diskSpace.free_mb < 2000
                ? 'bg-amber-50 dark:bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/30'
                : 'bg-slate-100 dark:bg-white/[0.03] text-slate-600 dark:text-slate-400 border-slate-200 dark:border-white/[0.08]'
            }`}
            title={`Storage location: ${diskSpace.path}`}
          >
            <HardDrive className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
            <span>
              {diskSpace.free_mb < 1024
                ? t('bulkInput.freeMb', { mb: diskSpace.free_mb.toFixed(0) })
                : t('bulkInput.freeGb', { gb: (diskSpace.free_mb / 1024).toFixed(1) })}
            </span>
          </div>
        </div>
      )}
    </div>
  );
};
