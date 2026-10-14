import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Download,
  Folder,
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
} from 'lucide-react';
import { api } from '../services/api';
import {
  AudioBitrate,
  DiskSpaceResponse,
  DownloadMode,
  FolderOrganizationTemplate,
  VideoQuality,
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
      folder_template?: FolderOrganizationTemplate;
      rate_limit_kbps?: number | null;
    }
  ) => Promise<void>;
  isSubmitting?: boolean;
}

export const BulkUrlInput: React.FC<BulkUrlInputProps> = ({
  onDownloadAll,
  isSubmitting = false,
}) => {
  const [inputText, setInputText] = useState<string>('');
  const [cleanedUrls, setCleanedUrls] = useState<string[]>([]);
  const [alreadyDownloadedUrls, setAlreadyDownloadedUrls] = useState<string[]>([]);
  const [isCleaning, setIsCleaning] = useState<boolean>(false);
  const [mode, setMode] = useState<DownloadMode>('mp3');
  const [videoQuality, setVideoQuality] = useState<VideoQuality>('1080p');
  const [audioBitrate, setAudioBitrate] = useState<AudioBitrate>('320');
  const [outputFolder, setOutputFolder] = useState<string>('');
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  // Audio, Metadata & Workflow Toggles
  const [embedMetadata, setEmbedMetadata] = useState<boolean>(true);
  const [normalizeAudio, setNormalizeAudio] = useState<boolean>(false);
  const [removeSponsors, setRemoveSponsors] = useState<boolean>(false);
  const [splitChapters, setSplitChapters] = useState<boolean>(false);
  const [folderTemplate, setFolderTemplate] = useState<FolderOrganizationTemplate>('flat');
  const [bandwidthLimit, setBandwidthLimit] = useState<number | null>(null);
  const [showAdvanced, setShowAdvanced] = useState<boolean>(false);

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
          `${res.valid_urls.length} valid YouTube ${
            res.valid_urls.length === 1 ? 'link' : 'links'
          } extracted`,
        ];
        if (res.discarded_count > 0) {
          parts.push(`${res.discarded_count} non-link items removed`);
        }
        if (duplicates.length > 0) {
          parts.push(`${duplicates.length} duplicate ${duplicates.length === 1 ? 'link' : 'links'} in history`);
        }
        setStatusMessage(parts.join(' • '));
      } else {
        setStatusMessage('No valid YouTube links found in input text.');
      }
    } catch (err) {
      console.error('Failed to clean links:', err);
    } finally {
      setIsCleaning(false);
    }
  };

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
      `${filtered.length} unique links remaining • ${duplicateSet.size} duplicates removed`
    );
  };

  /**
   * Native PyWebView Folder Dialog selector.
   */
  const handleSelectFolder = async () => {
    const selected = await api.selectFolder();
    if (selected) {
      setOutputFolder(selected);
    }
  };

  /**
   * Submit download batch.
   */
  const handleDownload = async () => {
    const textToSubmit = inputText.trim();
    if (!textToSubmit) return;

    const quality = mode === 'mp3' ? audioBitrate : videoQuality;
    await onDownloadAll(textToSubmit, mode, quality, outputFolder || undefined, {
      embed_metadata: embedMetadata,
      normalize_audio: normalizeAudio,
      remove_sponsors: removeSponsors,
      split_chapters: splitChapters,
      folder_template: folderTemplate,
      rate_limit_kbps: bandwidthLimit,
    });
    setInputText('');
    setCleanedUrls([]);
    setAlreadyDownloadedUrls([]);
    setStatusMessage(null);
  };

  const hasValidUrls = cleanedUrls.length > 0 || inputText.trim().length > 0;

  return (
    <div className="glass-panel rounded-3xl p-6 sm:p-8 shadow-2xl relative overflow-hidden transition-all duration-300 hover:border-white/15 space-y-6">
      {/* Subtle Specular Rim Light */}
      <div className="absolute top-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-white/20 to-transparent pointer-events-none" />

      {/* Card Header & Fast Actions */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-xl bg-gradient-to-tr from-blue-600/20 to-violet-600/20 text-blue-400 border border-blue-500/20 shadow-inner">
            <Sparkles className="w-5 h-5 text-blue-400" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-white tracking-tight flex items-center gap-2">
              <span>Bulk YouTube Link Importer</span>
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Paste URLs or drop a <code>.txt</code> / <code>.csv</code> file. Duplicates are automatically detected.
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
            className="glass-pill inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-medium text-slate-300 hover:text-white rounded-xl transition-all duration-200 active:scale-95"
            title="Import links from .txt, .csv, or .md file"
          >
            <UploadCloud className="w-3.5 h-3.5 text-blue-400" />
            <span>Import File</span>
          </button>

          <button
            type="button"
            onClick={() => cleanInputText(inputText)}
            disabled={!inputText.trim() || isCleaning}
            className="glass-pill inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-medium text-slate-300 hover:text-white rounded-xl transition-all duration-200 disabled:opacity-40 disabled:cursor-not-allowed active:scale-95"
          >
            <Wand2 className="w-3.5 h-3.5 text-blue-400" />
            <span>{isCleaning ? 'Cleaning...' : 'Clean Links'}</span>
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
          placeholder="Paste one or multiple YouTube links here...&#10;https://www.youtube.com/watch?v=dQw4w9WgXcQ&#10;https://youtu.be/abcdefghijk"
          className="w-full bg-[#030712]/70 border border-white/[0.08] focus:border-blue-500/60 focus:ring-4 focus:ring-blue-500/10 rounded-2xl p-4 text-xs sm:text-sm font-mono text-slate-200 placeholder-slate-600 focus:outline-none transition-all duration-200 resize-y shadow-inner backdrop-blur-md"
        />

        {/* Drag Overlay */}
        {isDragging && (
          <div className="absolute inset-0 bg-[#030712]/95 border-2 border-dashed border-blue-500 rounded-2xl flex flex-col items-center justify-center pointer-events-none z-10 backdrop-blur-md">
            <UploadCloud className="w-10 h-10 text-blue-400 animate-bounce mb-2" />
            <p className="text-sm font-semibold text-white">Drop your file to extract links</p>
            <p className="text-xs text-slate-400">Supports .txt, .csv, and .md files</p>
          </div>
        )}

        {/* Live Status Badge & Skip Duplicates Action */}
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
          {statusMessage && (
            <div className="flex items-center gap-2">
              {cleanedUrls.length > 0 ? (
                <span className="inline-flex items-center gap-1.5 text-emerald-300 font-medium bg-emerald-500/10 border border-emerald-500/25 px-3 py-1 rounded-full shadow-[0_0_15px_rgba(16,185,129,0.15)]">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                  <span>{statusMessage}</span>
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-amber-300 font-medium bg-amber-500/10 border border-amber-500/25 px-3 py-1 rounded-full shadow-[0_0_15px_rgba(245,158,11,0.15)]">
                  <AlertCircle className="w-3.5 h-3.5 text-amber-400" />
                  <span>{statusMessage}</span>
                </span>
              )}
            </div>
          )}

          {alreadyDownloadedUrls.length > 0 && (
            <button
              type="button"
              onClick={handleSkipDuplicates}
              className="inline-flex items-center gap-1.5 px-3 py-1 text-xs font-medium bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/30 rounded-full transition-all shadow-[0_0_12px_rgba(245,158,11,0.15)]"
              title="Remove links that were already downloaded in previous sessions"
            >
              <Filter className="w-3.5 h-3.5" />
              <span>Skip {alreadyDownloadedUrls.length} Already Downloaded</span>
            </button>
          )}
        </div>
      </div>

      {/* Primary Format & Quality Controls */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 pt-1">
        {/* Output Format Switcher */}
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-1.5">Output Format</label>
          <div className="grid grid-cols-2 gap-1 bg-[#030712]/70 p-1 rounded-2xl border border-white/[0.08] backdrop-blur-md shadow-inner">
            <button
              type="button"
              onClick={() => setMode('mp3')}
              className={`flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl text-xs font-medium transition-all duration-200 ${
                mode === 'mp3'
                  ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-[0_0_20px_rgba(59,130,246,0.35)]'
                  : 'text-slate-400 hover:text-white hover:bg-white/[0.03]'
              }`}
            >
              <Music className="w-3.5 h-3.5" />
              <span>MP3 Audio</span>
            </button>
            <button
              type="button"
              onClick={() => setMode('video')}
              className={`flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl text-xs font-medium transition-all duration-200 ${
                mode === 'video'
                  ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-[0_0_20px_rgba(59,130,246,0.35)]'
                  : 'text-slate-400 hover:text-white hover:bg-white/[0.03]'
              }`}
            >
              <Video className="w-3.5 h-3.5" />
              <span>MP4 Video</span>
            </button>
          </div>
        </div>

        {/* Quality / Bitrate Selector */}
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-1.5">
            {mode === 'mp3' ? 'MP3 Quality & Bitrate' : 'Video Resolution'}
          </label>
          {mode === 'mp3' ? (
            <select
              value={audioBitrate}
              onChange={(e) => setAudioBitrate(e.target.value as AudioBitrate)}
              className="w-full bg-[#030712]/80 border border-white/[0.08] text-slate-200 text-xs rounded-2xl p-2.5 focus:outline-none focus:border-blue-500/60 focus:ring-2 focus:ring-blue-500/20 backdrop-blur-md"
            >
              <option value="320">320 kbps (High Fidelity CBR)</option>
              <option value="192">192 kbps (Standard Quality CBR)</option>
              <option value="128">128 kbps (Compact CBR)</option>
              <option value="V0">V0 (~245 kbps Transparent VBR)</option>
              <option value="V2">V2 (~190 kbps Standard VBR)</option>
            </select>
          ) : (
            <select
              value={videoQuality}
              onChange={(e) => setVideoQuality(e.target.value as VideoQuality)}
              className="w-full bg-[#030712]/80 border border-white/[0.08] text-slate-200 text-xs rounded-2xl p-2.5 focus:outline-none focus:border-blue-500/60 focus:ring-2 focus:ring-blue-500/20 backdrop-blur-md"
            >
              <option value="best">Best Available (4K / 1440p / Source)</option>
              <option value="1080p">1080p Full HD</option>
              <option value="720p">720p HD</option>
            </select>
          )}
        </div>

        {/* Download Location */}
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-1.5">Destination Directory</label>
          <div className="flex gap-2">
            <input
              type="text"
              readOnly
              value={outputFolder || 'Default: ~/Downloads'}
              placeholder="Default Downloads folder"
              className="w-full bg-[#030712]/80 border border-white/[0.08] text-slate-300 text-xs rounded-2xl px-3 py-2.5 truncate focus:outline-none backdrop-blur-md font-mono"
            />
            <button
              type="button"
              onClick={handleSelectFolder}
              title="Select folder via native OS file dialog"
              className="px-3.5 glass-pill hover:bg-white/[0.08] text-slate-200 rounded-2xl transition-all duration-200 flex items-center justify-center shrink-0 active:scale-95"
            >
              <Folder className="w-4 h-4 text-blue-400" />
            </button>
          </div>
        </div>

        {/* Action Button - Glowing Blue Pill from Inspiration Screenshot */}
        <div className="flex flex-col justify-end">
          <button
            type="button"
            onClick={handleDownload}
            disabled={!hasValidUrls || isSubmitting}
            className="glass-button-glow w-full py-2.5 px-5 text-white text-xs font-semibold rounded-2xl transition-all duration-300 flex items-center justify-center gap-2 tracking-wide disabled:opacity-40 disabled:cursor-not-allowed disabled:shadow-none active:scale-[0.98]"
          >
            <Download className="w-4 h-4" />
            <span>{isSubmitting ? 'Starting...' : 'Download All Links'}</span>
            <ArrowRight className="w-3.5 h-3.5 opacity-80" />
          </button>
        </div>
      </div>

      {/* Advanced Settings Toggle & Drawer */}
      <div className="pt-2 border-t border-white/[0.06]">
        <button
          type="button"
          onClick={() => setShowAdvanced(!showAdvanced)}
          className="text-xs font-medium text-slate-400 hover:text-white flex items-center gap-1.5 transition-colors py-1"
        >
          <SlidersHorizontal className="w-3.5 h-3.5 text-blue-400" />
          <span>{showAdvanced ? 'Hide Advanced Options' : 'Show Advanced Audio & Organization Options'}</span>
        </button>

        {showAdvanced && (
          <div className="mt-3 p-4 rounded-2xl border border-white/[0.06] bg-white/[0.015] backdrop-blur-md space-y-4 animate-in fade-in duration-200">
            {/* Subfolders & Throttling */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1.5 flex items-center gap-1.5">
                  <FolderTree className="w-3.5 h-3.5 text-blue-400" />
                  <span>Subfolder Organization Template</span>
                </label>
                <select
                  value={folderTemplate}
                  onChange={(e) => setFolderTemplate(e.target.value as FolderOrganizationTemplate)}
                  className="w-full bg-[#030712]/80 border border-white/[0.08] text-slate-200 text-xs rounded-xl p-2.5 focus:outline-none focus:border-blue-500/60"
                >
                  <option value="flat">Flat (All files in target folder)</option>
                  <option value="by_uploader">By Channel / Uploader Subdirectory</option>
                  <option value="by_date">By Upload Date Subdirectory (YYYY-MM)</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1.5 flex items-center gap-1.5">
                  <Gauge className="w-3.5 h-3.5 text-blue-400" />
                  <span>Bandwidth Throttling Cap</span>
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
                  className="w-full bg-[#030712]/80 border border-white/[0.08] text-slate-200 text-xs rounded-xl p-2.5 focus:outline-none focus:border-blue-500/60"
                >
                  <option value="unlimited">Unlimited (Maximum Connection Speed)</option>
                  <option value="10240">10 MB/s Limit</option>
                  <option value="5120">5 MB/s Limit</option>
                  <option value="2048">2 MB/s Limit</option>
                </select>
              </div>
            </div>

            {/* Checkbox Toggles */}
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 text-xs text-slate-300 pt-1">
              <label className="flex items-center gap-2 cursor-pointer select-none hover:text-white transition-colors">
                <input
                  type="checkbox"
                  checked={embedMetadata}
                  onChange={(e) => setEmbedMetadata(e.target.checked)}
                  className="w-4 h-4 rounded bg-[#030712] border-white/20 text-blue-600 focus:ring-0"
                />
                <span>Embed ID3 &amp; Cover Art</span>
              </label>

              <label
                className={`flex items-center gap-2 cursor-pointer select-none transition-colors ${
                  mode === 'mp3' ? 'hover:text-white' : 'opacity-40 cursor-not-allowed'
                }`}
                title={mode !== 'mp3' ? 'Normalization is only available in MP3 mode' : undefined}
              >
                <input
                  type="checkbox"
                  checked={normalizeAudio}
                  disabled={mode !== 'mp3'}
                  onChange={(e) => setNormalizeAudio(e.target.checked)}
                  className="w-4 h-4 rounded bg-[#030712] border-white/20 text-blue-600 focus:ring-0 disabled:opacity-40"
                />
                <span>Normalize (EBU R128)</span>
              </label>

              <label className="flex items-center gap-2 cursor-pointer select-none hover:text-white transition-colors">
                <input
                  type="checkbox"
                  checked={removeSponsors}
                  onChange={(e) => setRemoveSponsors(e.target.checked)}
                  className="w-4 h-4 rounded bg-[#030712] border-white/20 text-blue-600 focus:ring-0"
                />
                <span>Strip Sponsors (SponsorBlock)</span>
              </label>

              <label className="flex items-center gap-2 cursor-pointer select-none hover:text-white transition-colors">
                <input
                  type="checkbox"
                  checked={splitChapters}
                  onChange={(e) => setSplitChapters(e.target.checked)}
                  className="w-4 h-4 rounded bg-[#030712] border-white/20 text-blue-600 focus:ring-0"
                />
                <span>Split Chapters to Tracks</span>
              </label>
            </div>
          </div>
        )}
      </div>

      {/* Disk Space & Security Footnote */}
      {diskSpace && (
        <div className="flex items-center justify-between text-[11px] text-slate-400 pt-1">
          <div
            className={`flex items-center gap-2 px-3 py-1 rounded-full border ${
              diskSpace.free_mb < 500
                ? 'bg-rose-500/10 text-rose-300 border-rose-500/30'
                : diskSpace.free_mb < 2000
                ? 'bg-amber-500/10 text-amber-300 border-amber-500/30'
                : 'bg-white/[0.03] text-slate-400 border-white/[0.08]'
            }`}
            title={`Storage location: ${diskSpace.path}`}
          >
            <HardDrive className="w-3.5 h-3.5 text-blue-400 shrink-0" />
            <span>
              {diskSpace.free_mb < 1024
                ? `${diskSpace.free_mb.toFixed(0)} MB Free`
                : `${(diskSpace.free_mb / 1024).toFixed(1)} GB Free Space`}
            </span>
          </div>

          <span className="text-slate-500 font-mono hidden sm:inline">
            Direct yt-dlp API • Local FFmpeg Conversion
          </span>
        </div>
      )}
    </div>
  );
};
