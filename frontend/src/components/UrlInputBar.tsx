import React, { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronUp, Clock, ListTree, Loader2, Play, Scissors, User, X } from 'lucide-react';
import { api } from '../services/api';
import { useTranslation } from '../hooks/useTranslation';
import { PreviewItem } from '../types';

export const TIME_RANGE_REGEX = /^(?:(\d{1,2}):)?([0-5]\d):([0-5]\d)$/;

export function isValidTimeInput(val: string): boolean {
  const clean = val.trim();
  if (!clean) return true;
  return TIME_RANGE_REGEX.test(clean);
}

interface UrlInputBarProps {
  url?: string | null;
  onDismiss?: () => void;
  onDownload?: () => void;
  startTime?: string;
  endTime?: string;
  onStartTimeChange?: (val: string) => void;
  onEndTimeChange?: (val: string) => void;
  splitChapters?: boolean;
  onSplitChaptersChange?: (val: boolean) => void;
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
  startTime = '',
  endTime = '',
  onStartTimeChange,
  onEndTimeChange,
  splitChapters = false,
  onSplitChaptersChange,
}) => {
  const { t } = useTranslation();
  const [preview, setPreview] = useState<PreviewItem | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isDismissed, setIsDismissed] = useState<boolean>(false);
  const [isTrimExpanded, setIsTrimExpanded] = useState<boolean>(false);
  const debounceTimerRef = useRef<number | null>(null);

  const hasCustomTimeRange = Boolean(startTime.trim() || endTime.trim());
  const isStartValid = isValidTimeInput(startTime);
  const isEndValid = isValidTimeInput(endTime);

  const maskTimeValue = (raw: string): string => raw.replace(/[^0-9:]/g, '').slice(0, 8);

  const handleClearRange = () => {
    onStartTimeChange?.('');
    onEndTimeChange?.('');
  };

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

  const renderPreview = () => {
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

  return (
    <div className="space-y-2">
      {/* Collapsible Trim & Chapters Bar */}
      <div className="rounded-xl border border-slate-200 dark:border-white/[0.08] bg-slate-50/70 dark:bg-white/[0.02] px-3 py-2 transition-colors">
        <button
          type="button"
          onClick={() => setIsTrimExpanded((prev) => !prev)}
          className="w-full flex items-center justify-between text-xs font-medium text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white transition-colors"
        >
          <span className="flex items-center gap-1.5">
            <Scissors className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
            <span>{t('bulkInput.trimAndChaptersTitle')}</span>
            {hasCustomTimeRange && (
              <span className="ml-1 px-1.5 py-0.2 text-[10px] font-mono rounded bg-blue-500/15 text-blue-600 dark:text-blue-300 border border-blue-500/30">
                {startTime.trim() || '00:00'}–{endTime.trim() || '∞'}
              </span>
            )}
            {splitChapters && !hasCustomTimeRange && (
              <span className="ml-1 px-1.5 py-0.2 text-[10px] font-mono rounded bg-indigo-500/15 text-indigo-600 dark:text-indigo-300 border border-indigo-500/30">
                {t('taskCard.splitChaptersBadge')}
              </span>
            )}
          </span>
          {isTrimExpanded ? (
            <ChevronUp className="w-3.5 h-3.5 text-slate-400" />
          ) : (
            <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
          )}
        </button>

        {isTrimExpanded && (
          <div className="mt-2.5 pt-2.5 border-t border-slate-200 dark:border-white/[0.06] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <input
                  type="text"
                  inputMode="numeric"
                  value={startTime}
                  onChange={(e) => onStartTimeChange?.(maskTimeValue(e.target.value))}
                  placeholder={t('bulkInput.startTimePlaceholder')}
                  aria-label={t('bulkInput.startTimePlaceholder')}
                  className={`w-36 h-8 px-2.5 text-xs font-mono rounded-lg bg-white dark:bg-[#030712]/80 border ${
                    isStartValid
                      ? 'border-slate-200 dark:border-white/10 focus:border-blue-500'
                      : 'border-rose-500 focus:border-rose-500'
                  } text-slate-800 dark:text-slate-200 focus:outline-none`}
                />
              </div>
              <span className="text-xs text-slate-400">–</span>
              <div className="relative">
                <input
                  type="text"
                  inputMode="numeric"
                  value={endTime}
                  onChange={(e) => onEndTimeChange?.(maskTimeValue(e.target.value))}
                  placeholder={t('bulkInput.endTimePlaceholder')}
                  aria-label={t('bulkInput.endTimePlaceholder')}
                  className={`w-36 h-8 px-2.5 text-xs font-mono rounded-lg bg-white dark:bg-[#030712]/80 border ${
                    isEndValid
                      ? 'border-slate-200 dark:border-white/10 focus:border-blue-500'
                      : 'border-rose-500 focus:border-rose-500'
                  } text-slate-800 dark:text-slate-200 focus:outline-none`}
                />
              </div>
              {hasCustomTimeRange && (
                <button
                  type="button"
                  onClick={handleClearRange}
                  title={t('bulkInput.clearTimeRange')}
                  aria-label={t('bulkInput.clearTimeRange')}
                  className="h-8 w-8 flex items-center justify-center rounded-lg border border-slate-200 dark:border-white/10 text-slate-500 hover:text-rose-600 dark:text-slate-400 dark:hover:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30 transition-colors"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <label
              className={`flex items-center gap-2 text-xs select-none ${
                hasCustomTimeRange
                  ? 'opacity-40 cursor-not-allowed text-slate-400'
                  : 'cursor-pointer text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
              }`}
              title={hasCustomTimeRange ? t('bulkInput.splitDisabledHint') : undefined}
            >
              <input
                type="checkbox"
                checked={hasCustomTimeRange ? false : splitChapters}
                disabled={hasCustomTimeRange}
                onChange={(e) => onSplitChaptersChange?.(e.target.checked)}
                className="w-4 h-4 rounded border-slate-300 dark:border-white/20 text-blue-600 focus:ring-0 disabled:opacity-40"
              />
              <ListTree className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
              <span>{t('bulkInput.splitChapters')}</span>
            </label>
          </div>
        )}

        {isTrimExpanded && (!isStartValid || !isEndValid) && (
          <p className="mt-1.5 text-[11px] text-rose-600 dark:text-rose-400">
            {t('bulkInput.invalidTimeFormat')}
          </p>
        )}
      </div>

      {renderPreview()}
    </div>
  );
};

