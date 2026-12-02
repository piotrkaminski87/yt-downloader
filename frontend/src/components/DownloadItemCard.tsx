import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FolderOpen,
  Music,
  Pause,
  Play,
  RefreshCw,
  Trash2,
  Video,
  XCircle,
  Zap,
} from 'lucide-react';
import { api } from '../services/api';
import { useTranslation } from '../hooks/useTranslation';
import { TaskProgress } from '../types';

interface DownloadItemCardProps {
  task: TaskProgress;
  onCancel: (taskId: string) => void;
  onRetry: (taskId: string) => void;
  onRemove: (taskId: string) => void;
  onPause?: (taskId: string) => void;
  onResume?: (taskId: string) => void;
}

function formatBytes(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return '0 MB';
  const mb = bytes / (1024 * 1024);
  if (mb >= 1024) {
    return `${(mb / 1024).toFixed(2)} GB`;
  }
  return `${mb.toFixed(1)} MB`;
}

function formatSpeed(bytesPerSec?: number | null): string {
  if (!bytesPerSec || bytesPerSec <= 0) return '';
  const mbps = bytesPerSec / (1024 * 1024);
  if (mbps >= 0.1) {
    return `${mbps.toFixed(1)} MB/s`;
  }
  const kbps = bytesPerSec / 1024;
  return `${kbps.toFixed(0)} KB/s`;
}

function formatDuration(seconds?: number | null): string {
  if (!seconds || seconds <= 0) return '';
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  const h = Math.floor(m / 60);
  const remM = m % 60;
  if (h > 0) {
    return `${h}:${remM.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  }
  return `${remM}:${s.toString().padStart(2, '0')}`;
}

export const DownloadItemCard: React.FC<DownloadItemCardProps> = ({
  task,
  onCancel,
  onRetry,
  onRemove,
  onPause,
  onResume,
}) => {
  const { t } = useTranslation();

  const {
    task_id,
    title,
    thumbnail,
    url,
    mode,
    video_quality,
    audio_bitrate,
    status,
    progress_percent,
    downloaded_bytes,
    total_bytes,
    speed_bps,
    eta_seconds,
    error_message,
    output_path,
    file_path,
    filePath,
    destinationPath,
    target_dir,
    split_chapters,
    start_time,
    end_time,
  } = task;

  const durationSeconds = (task as any).duration_seconds || (task as any).duration;
  const durationText = formatDuration(durationSeconds);

  const handleOpenFolder = (targetPath?: string | null) => {
    const pathToOpen = targetPath || file_path || output_path || filePath || destinationPath || target_dir;
    if (pathToOpen) {
      api.openFolder(pathToOpen, true);
    }
  };

  // Status badges and progress bar gradients
  let statusBadge = (
    <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-slate-100 dark:bg-white/[0.04] text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-white/10">
      <Clock className="w-3 h-3 text-slate-400" />
      <span>{t('taskCard.statusQueued')}</span>
    </span>
  );

  let progressBarGradient = 'from-blue-600 to-indigo-600';

  if (status === 'downloading') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-cyan-50 dark:bg-cyan-500/10 text-cyan-700 dark:text-cyan-300 border border-cyan-200 dark:border-cyan-500/30">
        <Zap className="w-3 h-3 text-cyan-600 dark:text-cyan-400 animate-pulse" />
        <span>{t('taskCard.statusDownloading')}</span>
      </span>
    );
    progressBarGradient = 'from-emerald-500 via-teal-500 to-cyan-500';
  } else if (status === 'compressing_mp3') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-purple-50 dark:bg-purple-500/10 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-500/30 animate-pulse">
        <Music className="w-3 h-3 text-purple-600 dark:text-purple-400" />
        <span>{t('taskCard.statusCompressing')}</span>
      </span>
    );
    progressBarGradient = 'from-purple-500 to-indigo-500 animate-pulse-fast';
  } else if (status === 'completed') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/30">
        <CheckCircle2 className="w-3 h-3 text-emerald-600 dark:text-emerald-400" />
        <span>{t('taskCard.statusCompleted')}</span>
      </span>
    );
    progressBarGradient = 'from-emerald-500 to-teal-400';
  } else if (status === 'error') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-rose-50 dark:bg-rose-500/10 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-500/30">
        <AlertTriangle className="w-3 h-3 text-rose-600 dark:text-rose-400" />
        <span>{t('taskCard.statusFailed')}</span>
      </span>
    );
    progressBarGradient = 'from-rose-500 to-red-500';
  } else if (status === 'paused') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-amber-50 dark:bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-500/30">
        <Pause className="w-3 h-3 text-amber-600 dark:text-amber-400" />
        <span>{t('taskCard.statusPaused') || 'Wstrzymano'}</span>
      </span>
    );
    progressBarGradient = 'from-amber-400 to-amber-500';
  } else if (status === 'cancelled') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-slate-100 dark:bg-white/[0.04] text-slate-500 dark:text-slate-400 border border-slate-200 dark:border-white/10">
        <XCircle className="w-3 h-3 text-slate-500" />
        <span>{t('taskCard.statusCancelled')}</span>
      </span>
    );
    progressBarGradient = 'from-slate-400 to-slate-500 dark:from-slate-700 dark:to-slate-800';
  }

  return (
    <div className="glass-panel rounded-xl p-3 sm:p-3.5 shadow-sm transition-all duration-150 relative overflow-hidden group">
      {/* Specular Top Shine */}
      <div className="absolute top-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-slate-400/15 dark:via-white/15 to-transparent pointer-events-none" />

      {/* 3-Column Compact Grid Layout */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center gap-3 sm:gap-4">
        {/* Left Column: 16:9 Thumbnail with Duration Badge */}
        <div className="w-24 sm:w-28 md:w-32 aspect-video rounded-lg bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-white/10 overflow-hidden shrink-0 relative flex items-center justify-center shadow-inner">
          {thumbnail ? (
            <img
              src={thumbnail}
              alt="thumbnail"
              className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
              loading="lazy"
            />
          ) : mode === 'mp3' ? (
            <Music className="w-5 h-5 text-blue-600 dark:text-blue-400" />
          ) : (
            <Video className="w-5 h-5 text-blue-600 dark:text-blue-400" />
          )}

          {durationText ? (
            <span className="absolute bottom-1 right-1 px-1.5 py-0.5 text-[10px] font-mono font-medium rounded bg-black/75 text-white/90 backdrop-blur-sm border border-white/10 shadow-sm">
              {durationText}
            </span>
          ) : null}
        </div>

        {/* Center Column: Title, Metadata, Progress Bar & Status Row */}
        <div className="flex-1 min-w-0 space-y-1.5 w-full">
          {/* Title (max 2 lines with tooltip) */}
          <h4
            className="text-xs sm:text-sm font-semibold text-slate-900 dark:text-white line-clamp-2 tracking-tight leading-snug"
            title={title || url}
          >
            {title || url}
          </h4>

          {/* Metadata Pills */}
          <div className="flex items-center gap-2 flex-wrap">
            <span className="px-2 py-0.5 rounded text-xs bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700/60 font-mono">
              {mode === 'mp3' ? `MP3 • ${audio_bitrate} kbps` : `MP4 • ${video_quality}`}
            </span>
            {(start_time || end_time) && (
              <span className="px-2 py-0.5 rounded text-xs bg-blue-50 dark:bg-blue-500/10 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-500/30 font-mono">
                ✂ {start_time || '00:00'}–{end_time || '∞'}
              </span>
            )}
            {split_chapters && !(start_time || end_time) && (
              <span className="px-2 py-0.5 rounded text-xs bg-indigo-50 dark:bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-500/30 font-medium">
                📑 {t('taskCard.splitChaptersBadge') || 'Rozdziały'}
              </span>
            )}
            {statusBadge}
          </div>

          {/* Separated Progress Bar */}
          <div className="w-full bg-slate-200 dark:bg-slate-800/80 rounded-full h-1.5 overflow-hidden border border-slate-300/60 dark:border-white/[0.08] shadow-inner p-px mt-1">
            <div
              className={`h-full rounded-full bg-gradient-to-r ${progressBarGradient} transition-all duration-150 ease-out`}
              style={{ width: `${Math.min(100, Math.max(0, progress_percent))}%` }}
            />
          </div>

          {/* Dedicated Status Row below the bar */}
          <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 dark:text-slate-400 pt-0.5">
            <div className="truncate pr-2">
              {status === 'downloading' && (
                <span>
                  {formatBytes(downloaded_bytes)}
                  {total_bytes ? ` / ${formatBytes(total_bytes)}` : ''}
                </span>
              )}
              {status === 'paused' && (
                <span className="text-amber-600 dark:text-amber-400">
                  {t('taskCard.statusPaused') || 'Wstrzymano'} ({formatBytes(downloaded_bytes)}
                  {total_bytes ? ` / ${formatBytes(total_bytes)}` : ''})
                </span>
              )}
              {status === 'compressing_mp3' && (
                <span className="text-purple-600 dark:text-purple-400">{t('taskCard.statusCompressing')}</span>
              )}
              {status === 'completed' && (
                <span className="text-emerald-600 dark:text-emerald-400">
                  {t('taskCard.ready')} ({formatBytes(downloaded_bytes || total_bytes)})
                </span>
              )}
              {status === 'error' && (
                <span className="text-rose-600 dark:text-rose-400 font-sans">{error_message || t('common.error')}</span>
              )}
              {status === 'queued' && (
                <span>{t('taskCard.statusQueued')}</span>
              )}
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {status === 'downloading' && speed_bps && (
                <span>{formatSpeed(speed_bps)}</span>
              )}
              {status === 'downloading' && eta_seconds !== null && eta_seconds !== undefined && (
                <span>ETA {eta_seconds}s</span>
              )}
              <span className="font-bold text-slate-900 dark:text-white">
                {progress_percent.toFixed(0)}%
              </span>
            </div>
          </div>
        </div>

        {/* Right Column: Actions */}
        <div className="flex sm:flex-col items-center justify-center gap-1 shrink-0 self-end sm:self-center">
          {status === 'completed' && (
            <button
              type="button"
              onClick={() => handleOpenFolder(file_path || output_path || filePath || destinationPath)}
              className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-400 hover:text-slate-900 dark:hover:text-white transition"
              title={t('taskCard.openFolder') || 'Pokaż w folderze'}
              aria-label="Pokaż w folderze"
            >
              <FolderOpen className="w-4 h-4" />
            </button>
          )}

          {(status === 'error' || status === 'cancelled') && (
            <button
              type="button"
              onClick={() => onRetry(task_id)}
              title={t('taskCard.retry')}
              className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-400 hover:text-blue-600 dark:hover:text-blue-400 transition"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          )}

          {['downloading', 'compressing_mp3'].includes(status) && onPause && (
            <button
              type="button"
              onClick={() => onPause(task_id)}
              title={t('taskCard.pause') || 'Wstrzymaj'}
              className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-400 hover:text-amber-500 dark:hover:text-amber-400 transition"
            >
              <Pause className="w-4 h-4" />
            </button>
          )}

          {status === 'paused' && onResume && (
            <button
              type="button"
              onClick={() => onResume(task_id)}
              title={t('taskCard.resume') || 'Wznów'}
              className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-400 hover:text-emerald-500 dark:hover:text-emerald-400 transition"
            >
              <Play className="w-4 h-4" />
            </button>
          )}

          {['queued', 'downloading', 'compressing_mp3', 'paused'].includes(status) ? (
            <button
              type="button"
              onClick={() => onCancel(task_id)}
              title={t('taskCard.cancel')}
              className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-400 hover:text-rose-500 dark:hover:text-rose-400 transition"
            >
              <XCircle className="w-4 h-4" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => onRemove(task_id)}
              title={t('taskCard.remove')}
              className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-400 hover:text-rose-500 dark:hover:text-rose-400 transition"
            >
              <Trash2 className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
