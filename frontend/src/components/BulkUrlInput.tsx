import React, { useState } from 'react';
import {
  Download,
  Folder,
  Music,
  Video,
  Wand2,
  CheckCircle2,
  AlertCircle,
  Sparkles,
} from 'lucide-react';
import { api } from '../services/api';
import { AudioBitrate, DownloadMode, VideoQuality } from '../types';

interface BulkUrlInputProps {
  onDownloadAll: (
    rawText: string,
    mode: DownloadMode,
    quality: string,
    outputDir?: string
  ) => Promise<void>;
  isSubmitting?: boolean;
}

export const BulkUrlInput: React.FC<BulkUrlInputProps> = ({
  onDownloadAll,
  isSubmitting = false,
}) => {
  const [inputText, setInputText] = useState<string>('');
  const [cleanedUrls, setCleanedUrls] = useState<string[]>([]);
  const [isCleaning, setIsCleaning] = useState<boolean>(false);
  const [mode, setMode] = useState<DownloadMode>('mp3');
  const [videoQuality, setVideoQuality] = useState<VideoQuality>('1080p');
  const [audioBitrate, setAudioBitrate] = useState<AudioBitrate>('320');
  const [outputFolder, setOutputFolder] = useState<string>('');
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  /**
   * Execute URL extraction and sanitization via backend API.
   */
  const cleanInputText = async (text: string) => {
    if (!text.trim()) {
      setCleanedUrls([]);
      setStatusMessage(null);
      return;
    }

    setIsCleaning(true);
    try {
      const res = await api.sanitizeUrls(text);
      setCleanedUrls(res.valid_urls);

      if (res.valid_urls.length > 0) {
        setInputText(res.valid_urls.join('\n'));
        setStatusMessage(
          `${res.valid_urls.length} valid YouTube ${
            res.valid_urls.length === 1 ? 'link' : 'links'
          } extracted${res.discarded_count > 0 ? ` • ${res.discarded_count} non-link items removed` : ''}`
        );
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
      // Let standard paste proceed, then trigger immediate clean on full content
      setTimeout(() => {
        const target = e.target as HTMLTextAreaElement;
        cleanInputText(target.value);
      }, 50);
    }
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
    await onDownloadAll(textToSubmit, mode, quality, outputFolder || undefined);
    setInputText('');
    setCleanedUrls([]);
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
            Paste chat logs, notes, or multiple links. Links are auto-cleaned, stripped of trackers, and verified.
          </p>
        </div>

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

      {/* Main Textarea */}
      <div className="relative">
        <textarea
          value={inputText}
          onChange={(e) => {
            setInputText(e.target.value);
            if (!e.target.value.trim()) {
              setCleanedUrls([]);
              setStatusMessage(null);
            }
          }}
          onPaste={handlePaste}
          rows={5}
          placeholder="Paste one or multiple YouTube links (or messy text containing links)...&#10;e.g.&#10;https://www.youtube.com/watch?v=dQw4w9WgXcQ&#10;https://youtu.be/abcdefghijk"
          className="w-full bg-slate-950 border border-slate-800 rounded-xl p-4 text-sm font-mono text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/50 focus:border-indigo-500 transition-all resize-y"
        />

        {/* Live Status Badge */}
        {statusMessage && (
          <div className="mt-2 flex items-center gap-2 text-xs">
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
      </div>

      {/* Controls Grid */}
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
            {mode === 'mp3' ? 'MP3 Bitrate (CBR)' : 'Video Quality'}
          </label>
          {mode === 'mp3' ? (
            <select
              value={audioBitrate}
              onChange={(e) => setAudioBitrate(e.target.value as AudioBitrate)}
              className="w-full bg-slate-950 border border-slate-800 text-slate-200 text-xs rounded-xl p-2.5 focus:outline-none focus:ring-2 focus:ring-indigo-500/50"
            >
              <option value="320">320 kbps (High Fidelity)</option>
              <option value="192">192 kbps (Standard Quality)</option>
              <option value="128">128 kbps (Compact Size)</option>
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
    </div>
  );
};
