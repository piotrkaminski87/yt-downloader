import React, { useEffect, useRef, useState } from 'react';
import { Clock, Loader2, Play, User, X } from 'lucide-react';
import { api } from '../services/api';
import { PreviewItem } from '../types';

interface UrlInputBarProps {
  url?: string | null;
  onDismiss?: () => void;
  onDownload?: () => void;
}

function formatDuration(sec?: number | null): string {
  if (!sec || sec <= 0) return '';
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = Math.floor(sec % 60);
  if (h > 0) {
    return `${h}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  }
  return `${m}:${s.toString().padStart(2, '0')}`;
}

export const UrlInputBar: React.FC<UrlInputBarProps> = ({
  url,
  onDismiss,
  onDownload,
}) => {
  const [preview, setPreview] = useState<PreviewItem | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isDismissed, setIsDismissed] = useState<boolean>(false);
  const debounceTimerRef = useRef<number | null>(null);

  // Extract first valid candidate URL from input
  const extractFirstYoutubeUrl = (text?: string | null): string | null => {
    if (!text) return null;
    const match = text.match(
      /https?:\/\/(?:www\.)?(?:youtube\.com\/(?:watch\?v=|embed\/|v\/|shorts\/|live\/)|youtu\.be\/)[\w\-]+/i
    );
    return match ? match[0] : null;
  };

  const detectedUrl = extractFirstYoutubeUrl(url);

  useEffect(() => {
    setIsDismissed(false);
    if (!detectedUrl) {
      setPreview(null);
      setIsLoading(false);
      return;
    }

    if (debounceTimerRef.current) {
      clearTimeout(debounceTimerRef.current);
    }

    setIsLoading(true);

    debounceTimerRef.current = window.setTimeout(async () => {
      try {
        const data = await api.previewUrl(detectedUrl);
        if (data && data.title && data.title !== 'Podgląd niedostępny') {
          setPreview(data);
        } else {
          setPreview(null);
        }
      } catch (err) {
        console.debug('Quick URL preview note:', err);
        setPreview(null);
      } finally {
        setIsLoading(false);
      }
    }, 300);

    return () => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
    };
  }, [detectedUrl]);

  if (!detectedUrl || isDismissed) {
    return null;
  }

  if (isLoading && !preview) {
    return (
      <div className="mt-2.5 p-3 rounded-2xl border border-slate-200 dark:border-white/[0.08] bg-white/70 dark:bg-[#030712]/60 backdrop-blur-md flex items-center gap-3 animate-pulse">
        <div className="w-16 h-10 rounded-lg bg-slate-200 dark:bg-white/[0.06] shrink-0" />
        <div className="flex-1 space-y-1.5 min-w-0">
          <div className="h-3 bg-slate-200 dark:bg-white/[0.06] rounded w-3/4" />
          <div className="h-2.5 bg-slate-200 dark:bg-white/[0.06] rounded w-1/3" />
        </div>
        <Loader2 className="w-4 h-4 text-blue-600 dark:text-blue-400 animate-spin shrink-0" />
      </div>
    );
  }

  if (!preview) {
    return null;
  }

  return (
    <div className="mt-2.5 p-2.5 sm:p-3 rounded-2xl border border-blue-500/30 dark:border-blue-400/20 bg-blue-50/50 dark:bg-blue-950/20 backdrop-blur-md flex items-center justify-between gap-3 shadow-md animate-in fade-in slide-in-from-top-2 duration-200 group">
      {/* Thumbnail with overlay duration */}
      <div className="flex items-center gap-3 min-w-0">
        <div className="relative w-16 h-10 sm:w-20 sm:h-12 rounded-lg overflow-hidden bg-slate-200 dark:bg-black/60 shrink-0 border border-slate-200 dark:border-white/10 shadow-sm">
          {preview.thumbnail ? (
            <img
              src={preview.thumbnail}
              alt="preview thumbnail"
              className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
              loading="lazy"
            />
          ) : (
            <div className="w-full h-full flex items-center justify-center text-blue-600 dark:text-blue-400">
              <Play className="w-5 h-5 fill-current opacity-80" />
            </div>
          )}
          {preview.duration_seconds ? (
            <span className="absolute bottom-0.5 right-0.5 text-[9px] font-mono px-1 py-0.2 bg-black/80 text-white rounded font-medium">
              {formatDuration(preview.duration_seconds)}
            </span>
          ) : null}
        </div>

        {/* Video metadata */}
        <div className="min-w-0 pr-1">
          <h4
            className="text-xs sm:text-sm font-semibold text-slate-900 dark:text-white truncate tracking-tight"
            title={preview.title}
          >
            {preview.title}
          </h4>
          <div className="flex items-center gap-3 mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
            {preview.channel && (
              <span className="inline-flex items-center gap-1 truncate max-w-[150px] sm:max-w-[220px]">
                <User className="w-3 h-3 text-slate-400" />
                <span className="truncate">{preview.channel}</span>
              </span>
            )}
            {preview.duration_seconds ? (
              <span className="inline-flex items-center gap-1">
                <Clock className="w-3 h-3 text-slate-400" />
                <span>{formatDuration(preview.duration_seconds)}</span>
              </span>
            ) : null}
          </div>
        </div>
      </div>

      {/* Actions */}
      <div className="flex items-center gap-1.5 shrink-0">
        {onDownload && (
          <button
            type="button"
            onClick={onDownload}
            className="px-3 py-1.5 text-xs font-semibold rounded-xl bg-blue-600 hover:bg-blue-700 text-white shadow-sm active:scale-95 transition-all"
          >
            Pobierz
          </button>
        )}
        <button
          type="button"
          onClick={() => {
            setIsDismissed(true);
            if (onDismiss) onDismiss();
          }}
          className="p-1.5 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 rounded-lg transition-colors"
          title="Zamknij podgląd"
          aria-label="Zamknij podgląd"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  );
};

