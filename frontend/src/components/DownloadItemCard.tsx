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
  } = task;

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
    progressBarGradient = 'from-cyan-500 via-blue-500 to-indigo-600';
  } else if (status === 'compressing_mp3') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-purple-50 dark:bg-purple-500/10 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-500/30 animate-pulse">
        <Music className="w-3 h-3 text-purple-600 dark:text-purple-400" />
        <span>{t('taskCard.statusCompressing')}</span>
      </span>
    );
    progressBarGradient = 'from-purple-500 to-fuchsia-500 animate-pulse-fast';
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
    progressBarGradient = 'from-rose-500 to-red-600';
  } else if (status === 'paused') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-amber-50 dark:bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-500/30">
        <Pause className="w-3 h-3 text-amber-600 dark:text-amber-400" />
        <span>{t('taskCard.statusPaused') || 'Wstrzymano'}</span>
      </span>
    );
    progressBarGradient = 'from-amber-400 to-amber-600';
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
    <div className="glass-panel rounded-xl p-2.5 sm:p-3 shadow-sm transition-all duration-300 relative overflow-hidden group space-y-2">
      {/* Specular Top Shine */}
      <div className="absolute top-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-slate-400/15 dark:via-white/15 to-transparent pointer-events-none" />

      {/* Top Details Row */}
      <div className="flex items-start justify-between gap-2.5">
        {/* Thumbnail & Title */}
        <div className="flex items-start gap-3 min-w-0">
          <div className="w-14 h-9 sm:w-16 sm:h-10 rounded-lg bg-slate-100 dark:bg-[#030712] border border-slate-200 dark:border-white/10 overflow-hidden shrink-0 flex items-center justify-center relative shadow-inner">
            {thumbnail ? (
              <img
                src={thumbnail}
                alt="thumbnail"
                className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                loading="lazy"
              />
            ) : mode === 'mp3' ? (
              <Music className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            ) : (
              <Video className="w-4 h-4 text-blue-600 dark:text-blue-400" />
            )}
          </div>

          <div className="min-w-0">
            <h4
              className="text-xs sm:text-sm font-semibold text-slate-900 dark:text-white truncate tracking-tight"
              title={title || url}
            >
              {title || url}
            </h4>
            <div className="flex items-center gap-2 mt-0.5">
              {/* Format Badge */}
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-slate-100 dark:bg-white/[0.05] text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-white/[0.08]">
                {mode === 'mp3' ? `MP3 • ${audio_bitrate} kbps` : `MP4 • ${video_quality}`}
              </span>
              {statusBadge}
            </div>
          </div>
        </div>

        {/* Action Buttons */}
        <div className="flex items-center gap-1 shrink-0">
          {status === 'completed' && (
            <button
              type="button"
              onClick={() => handleOpenFolder(file_path || output_path || filePath || destinationPath)}
              className="p-1.5 text-slate-400 hover:text-white hover:bg-slate-800/60 rounded-lg transition-colors"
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
              className="p-1.5 glass-pill hover:bg-blue-100 dark:hover:bg-blue-500/20 text-slate-500 dark:text-slate-400 hover:text-blue-700 dark:hover:text-blue-300 rounded-lg transition-all shadow-sm active:scale-95"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
          )}

          {/* Pause Button for Active Downloads */}
          {['downloading', 'compressing_mp3'].includes(status) && onPause && (
            <button
              type="button"
              onClick={() => onPause(task_id)}
              title={t('taskCard.pause') || 'Wstrzymaj'}
              className="p-1.5 glass-pill hover:bg-amber-100 dark:hover:bg-amber-500/20 text-slate-500 dark:text-slate-400 hover:text-amber-700 dark:hover:text-amber-300 rounded-lg transition-all shadow-sm active:scale-95"
            >
              <Pause className="w-3.5 h-3.5" />
            </button>
          )}

          {/* Resume Button for Paused Downloads */}
          {status === 'paused' && onResume && (
            <button
              type="button"
              onClick={() => onResume(task_id)}
              title={t('taskCard.resume') || 'Wznów'}
              className="p-1.5 glass-pill hover:bg-emerald-100 dark:hover:bg-emerald-500/20 text-slate-500 dark:text-slate-400 hover:text-emerald-700 dark:hover:text-emerald-300 rounded-lg transition-all shadow-sm active:scale-95"
            >
              <Play className="w-3.5 h-3.5" />
            </button>
          )}

          {['queued', 'downloading', 'compressing_mp3', 'paused'].includes(status) ? (
            <button
              type="button"
              onClick={() => onCancel(task_id)}
              title={t('taskCard.cancel')}
              className="p-1.5 glass-pill hover:bg-rose-100 dark:hover:bg-rose-500/20 text-slate-500 dark:text-slate-400 hover:text-rose-700 dark:hover:text-rose-300 rounded-lg transition-all shadow-sm active:scale-95"
            >
              <XCircle className="w-3.5 h-3.5" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => onRemove(task_id)}
              title={t('taskCard.remove')}
              className="p-1.5 glass-pill hover:bg-slate-200 dark:hover:bg-white/[0.08] text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white rounded-lg transition-all shadow-sm active:scale-95"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Progress Track & Rate Details */}
      <div className="space-y-1">
        <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 dark:text-slate-400">
          <div>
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
          </div>

          <div className="flex items-center gap-2.5">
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

        {/* Progress Bar */}
        <div className="w-full bg-slate-200 dark:bg-[#030712]/80 rounded-full h-1.5 overflow-hidden border border-slate-300 dark:border-white/[0.08] shadow-inner p-px">
          <div
            className={`h-full rounded-full bg-gradient-to-r ${progressBarGradient} transition-all duration-200 ease-out shadow-sm`}
            style={{ width: `${Math.min(100, Math.max(0, progress_percent))}%` }}
          />
        </div>
      </div>
    </div>
  );
};
