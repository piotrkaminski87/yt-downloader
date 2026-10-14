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
    <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-6">
      {/* Textarea Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100 flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-indigo-400" />
            Bulk YouTube Link Importer
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            Paste links or drag &amp; drop a <code>.txt</code> / <code>.csv</code> file. Duplicate downloads from history are automatically flagged.
          </p>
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
            className="inline-flex items-center gap-2 px-3 py-1.5 text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 rounded-lg transition-colors"
            title="Import links from .txt, .csv, or .md file"
          >
            <UploadCloud className="w-3.5 h-3.5 text-indigo-400" />
            Import File
          </button>

          <button
            type="button"
            onClick={() => cleanInputText(inputText)}
            disabled={!inputText.trim() || isCleaning}
            className="inline-flex items-center gap-2 px-3.5 py-1.5 text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <Wand2 className="w-3.5 h-3.5 text-indigo-400" />
            {isCleaning ? 'Cleaning...' : 'Clean & Extract Links'}
          </button>
        </div>
      </div>

      {/* Main Drag-and-Drop Area & Textarea */}
      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={`relative rounded-xl transition-all ${
          isDragging ? 'ring-2 ring-indigo-500 bg-indigo-950/20' : ''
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
          placeholder="Paste YouTube links or drag and drop a .txt / .csv file here...&#10;e.g.&#10;https://www.youtube.com/watch?v=dQw4w9WgXcQ&#10;https://youtu.be/abcdefghijk"
          className="w-full bg-slate-950 border border-slate-800 rounded-xl p-4 text-sm font-mono text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/50 focus:border-indigo-500 transition-all resize-y"
        />

        {/* Drag Overlay */}
        {isDragging && (
          <div className="absolute inset-0 bg-slate-950/90 border-2 border-dashed border-indigo-500 rounded-xl flex flex-col items-center justify-center pointer-events-none z-10">
            <UploadCloud className="w-10 h-10 text-indigo-400 animate-bounce mb-2" />
            <p className="text-sm font-semibold text-slate-100">Drop your file to extract links</p>
            <p className="text-xs text-slate-400">Supports .txt, .csv, and .md files</p>
          </div>
        )}

        {/* Live Status Badge & Skip Duplicates Action */}
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
          {statusMessage && (
            <div className="flex items-center gap-2">
              {cleanedUrls.length > 0 ? (
                <span className="inline-flex items-center gap-1.5 text-emerald-400 font-medium bg-emerald-950/40 border border-emerald-800/50 px-2.5 py-1 rounded-md">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  {statusMessage}
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-amber-400 font-medium bg-amber-950/40 border border-amber-800/50 px-2.5 py-1 rounded-md">
                  <AlertCircle className="w-3.5 h-3.5" />
                  {statusMessage}
                </span>
              )}
            </div>
          )}

          {alreadyDownloadedUrls.length > 0 && (
            <button
              type="button"
              onClick={handleSkipDuplicates}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium bg-amber-950/60 hover:bg-amber-900/60 text-amber-300 border border-amber-800/60 rounded-md transition-colors"
              title="Remove links that were already downloaded in previous sessions"
            >
              <Filter className="w-3.5 h-3.5" />
              Skip {alreadyDownloadedUrls.length} Already Downloaded
            </button>
          )}
        </div>
      </div>

      {/* Primary Controls Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 pt-2">
        {/* Mode Selector */}
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-1.5">Output Format</label>
          <div className="grid grid-cols-2 gap-1 bg-slate-950 p-1 rounded-xl border border-slate-800">
            <button
              type="button"
              onClick={() => setMode('mp3')}
              className={`flex items-center justify-center gap-2 py-2 px-3 rounded-lg text-xs font-medium transition-all ${
                mode === 'mp3'
                  ? 'bg-indigo-600 text-white shadow-md'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Music className="w-3.5 h-3.5" />
              MP3 Audio
            </button>
            <button
              type="button"
              onClick={() => setMode('video')}
              className={`flex items-center justify-center gap-2 py-2 px-3 rounded-lg text-xs font-medium transition-all ${
                mode === 'video'
                  ? 'bg-indigo-600 text-white shadow-md'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Video className="w-3.5 h-3.5" />
              MP4 Video
            </button>
          </div>
        </div>

        {/* Quality / Bitrate Selector */}
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-1.5">
            {mode === 'mp3' ? 'MP3 Quality & Bitrate' : 'Video Quality'}
          </label>
          {mode === 'mp3' ? (
            <select
              value={audioBitrate}
              onChange={(e) => setAudioBitrate(e.target.value as AudioBitrate)}
              className="w-full bg-slate-950 border border-slate-800 text-slate-200 text-xs rounded-xl p-2.5 focus:outline-none focus:ring-2 focus:ring-indigo-500/50"
            >
              <option value="320">320 kbps (High Fidelity CBR)</option>
              <option value="192">192 kbps (Standard Quality CBR)</option>
              <option value="128">128 kbps (Compact Size CBR)</option>
              <option value="V0">V0 (~245 kbps Transparent VBR)</option>
              <option value="V2">V2 (~190 kbps Standard VBR)</option>
            </select>
          ) : (
            <select
              value={videoQuality}
              onChange={(e) => setVideoQuality(e.target.value as VideoQuality)}
              className="w-full bg-slate-950 border border-slate-800 text-slate-200 text-xs rounded-xl p-2.5 focus:outline-none focus:ring-2 focus:ring-indigo-500/50"
            >
              <option value="best">Best Available</option>
              <option value="1080p">1080p Full HD</option>
              <option value="720p">720p HD</option>
            </select>
          )}
        </div>

        {/* Output Directory Picker */}
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-1.5">Download Location</label>
          <div className="flex gap-2">
            <input
              type="text"
              readOnly
              value={outputFolder || 'Default: ~/Downloads/YT-Downloader'}
              placeholder="Default Downloads folder"
              className="w-full bg-slate-950 border border-slate-800 text-slate-300 text-xs rounded-xl px-3 py-2.5 truncate focus:outline-none"
            />
            <button
              type="button"
              onClick={handleSelectFolder}
              title="Browse folder via native desktop dialog"
              className="px-3 bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 rounded-xl transition-colors flex items-center justify-center shrink-0"
            >
              <Folder className="w-4 h-4 text-indigo-400" />
            </button>
          </div>
        </div>

        {/* Action Button */}
        <div className="flex flex-col justify-end">
          <button
            type="button"
            onClick={handleDownload}
            disabled={!hasValidUrls || isSubmitting}
            className="w-full py-2.5 px-4 bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold rounded-xl shadow-lg shadow-indigo-600/30 transition-all flex items-center justify-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed disabled:shadow-none"
          >
            <Download className="w-4 h-4" />
            {isSubmitting ? 'Starting Downloads...' : 'Download All Links'}
          </button>
        </div>
      </div>

      {/* Advanced Settings Row: Organization Template & Bandwidth Throttling */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-1">
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-1.5 flex items-center gap-1.5">
            <FolderTree className="w-3.5 h-3.5 text-indigo-400" />
            Subfolder Organization Template
          </label>
          <select
            value={folderTemplate}
            onChange={(e) => setFolderTemplate(e.target.value as FolderOrganizationTemplate)}
            className="w-full bg-slate-950 border border-slate-800 text-slate-200 text-xs rounded-xl p-2.5 focus:outline-none focus:ring-2 focus:ring-indigo-500/50"
          >
            <option value="flat">Flat (All files in target folder)</option>
            <option value="by_uploader">By Channel / Uploader Subdirectory</option>
            <option value="by_date">By Upload Date Subdirectory (YYYY-MM)</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-400 mb-1.5 flex items-center gap-1.5">
            <Gauge className="w-3.5 h-3.5 text-indigo-400" />
            Download Bandwidth Throttling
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
            className="w-full bg-slate-950 border border-slate-800 text-slate-200 text-xs rounded-xl p-2.5 focus:outline-none focus:ring-2 focus:ring-indigo-500/50"
          >
            <option value="unlimited">Unlimited (Maximum Connection Speed)</option>
            <option value="10240">10 MB/s Throttling Limit</option>
            <option value="5120">5 MB/s Throttling Limit</option>
            <option value="2048">2 MB/s Throttling Limit</option>
          </select>
        </div>
      </div>

      {/* Processing & Audio Quality Options Bar */}
      <div className="pt-3 border-t border-slate-800/80 flex flex-col md:flex-row md:items-center justify-between gap-3 text-xs text-slate-300">
        <div className="flex flex-wrap items-center gap-4 sm:gap-6">
          <label className="flex items-center gap-2 cursor-pointer select-none hover:text-white transition-colors">
            <input
              type="checkbox"
              checked={embedMetadata}
              onChange={(e) => setEmbedMetadata(e.target.checked)}
              className="w-4 h-4 rounded bg-slate-950 border-slate-700 text-indigo-600 focus:ring-indigo-500/40 focus:ring-offset-0"
            />
            <span>Embed Cover Art &amp; ID3 Tags</span>
          </label>

          <label
            className={`flex items-center gap-2 cursor-pointer select-none transition-colors ${
              mode === 'mp3' ? 'hover:text-white' : 'opacity-40 cursor-not-allowed'
            }`}
            title={mode !== 'mp3' ? 'Audio normalization is only available in MP3 mode' : undefined}
          >
            <input
              type="checkbox"
              checked={normalizeAudio}
              disabled={mode !== 'mp3'}
              onChange={(e) => setNormalizeAudio(e.target.checked)}
              className="w-4 h-4 rounded bg-slate-950 border-slate-700 text-indigo-600 focus:ring-indigo-500/40 focus:ring-offset-0 disabled:opacity-50"
            />
            <span>Normalize Volume (EBU R128)</span>
          </label>

          <label className="flex items-center gap-2 cursor-pointer select-none hover:text-white transition-colors">
            <input
              type="checkbox"
              checked={removeSponsors}
              onChange={(e) => setRemoveSponsors(e.target.checked)}
              className="w-4 h-4 rounded bg-slate-950 border-slate-700 text-indigo-600 focus:ring-indigo-500/40 focus:ring-offset-0"
            />
            <span>Skip Intros/Sponsors (SponsorBlock)</span>
          </label>

          <label className="flex items-center gap-2 cursor-pointer select-none hover:text-white transition-colors">
            <input
              type="checkbox"
              checked={splitChapters}
              onChange={(e) => setSplitChapters(e.target.checked)}
              className="w-4 h-4 rounded bg-slate-950 border-slate-700 text-indigo-600 focus:ring-indigo-500/40 focus:ring-offset-0"
            />
            <span>Split by YouTube Chapters</span>
          </label>
        </div>

        {/* Disk Space Indicator */}
        {diskSpace && (
          <div
            className={`flex items-center gap-2 text-xs font-mono px-3 py-1.5 rounded-lg border self-start md:self-auto ${
              diskSpace.free_mb < 500
                ? 'bg-rose-950/40 text-rose-400 border-rose-800/50'
                : diskSpace.free_mb < 2000
                ? 'bg-amber-950/40 text-amber-400 border-amber-800/50'
                : 'bg-slate-950 text-slate-400 border-slate-800'
            }`}
            title={`Storage location: ${diskSpace.path}`}
          >
            <HardDrive className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
            <span>
              {diskSpace.free_mb < 1024
                ? `${diskSpace.free_mb.toFixed(0)} MB Free`
                : `${(diskSpace.free_mb / 1024).toFixed(1)} GB Free`}
            </span>
            <span className="text-slate-500 text-[10px]">({diskSpace.percent_free}% available)</span>
          </div>
        )}
      </div>
    </div>
  );
};
