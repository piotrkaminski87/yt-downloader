import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FolderOpen,
  Music,
  RefreshCw,
  Trash2,
  Video,
  XCircle,
  Zap,
} from 'lucide-react';
import { api } from '../services/api';
import { TaskProgress } from '../types';

interface DownloadItemCardProps {
  task: TaskProgress;
  onCancel: (taskId: string) => void;
  onRetry: (taskId: string) => void;
  onRemove: (taskId: string) => void;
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
}) => {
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
  } = task;

  const handleOpenFolder = () => {
    if (output_path) {
      api.openFolder(output_path);
    }
  };

  // Status Styling & Label resolution
  let statusBadge = (
    <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-md bg-slate-800 text-slate-300 border border-slate-700">
      <Clock className="w-3 h-3 text-slate-400" />
      Queued in Pool
    </span>
  );

  let progressBarClass = 'bg-indigo-600';

  if (status === 'downloading') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-md bg-indigo-950/70 text-indigo-300 border border-indigo-800/60">
        <Zap className="w-3 h-3 text-indigo-400 animate-pulse" />
        Downloading
      </span>
    );
    progressBarClass = 'bg-indigo-500';
  } else if (status === 'compressing_mp3') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-md bg-purple-950/70 text-purple-300 border border-purple-800/60 animate-pulse">
        <Music className="w-3 h-3 text-purple-400" />
        Compressing MP3 via FFmpeg...
      </span>
    );
    progressBarClass = 'bg-purple-500 animate-pulse-fast';
  } else if (status === 'completed') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-md bg-emerald-950/70 text-emerald-300 border border-emerald-800/60">
        <CheckCircle2 className="w-3 h-3 text-emerald-400" />
        Completed
      </span>
    );
    progressBarClass = 'bg-emerald-500';
  } else if (status === 'error') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-md bg-rose-950/70 text-rose-300 border border-rose-800/60">
        <AlertTriangle className="w-3 h-3 text-rose-400" />
        Failed
      </span>
    );
    progressBarClass = 'bg-rose-500';
  } else if (status === 'cancelled') {
    statusBadge = (
      <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-md bg-slate-800 text-slate-400 border border-slate-700">
        <XCircle className="w-3 h-3 text-slate-500" />
        Cancelled
      </span>
    );
    progressBarClass = 'bg-slate-700';
  }

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 shadow-lg hover:border-slate-700/80 transition-all space-y-3">
      {/* Top Details Row */}
      <div className="flex items-start justify-between gap-3">
        {/* Thumbnail & Title */}
        <div className="flex items-start gap-3 min-w-0">
          <div className="w-14 h-10 rounded-lg bg-slate-950 border border-slate-800 overflow-hidden shrink-0 flex items-center justify-center relative">
            {thumbnail ? (
              <img
                src={thumbnail}
                alt="thumbnail"
                className="w-full h-full object-cover"
                loading="lazy"
              />
            ) : mode === 'mp3' ? (
              <Music className="w-5 h-5 text-indigo-400" />
            ) : (
              <Video className="w-5 h-5 text-indigo-400" />
            )}
          </div>

          <div className="min-w-0">
            <h4
              className="text-sm font-semibold text-slate-100 truncate"
              title={title || url}
            >
              {title || url}
            </h4>
            <div className="flex items-center gap-2 mt-1">
              {/* Format Badge */}
              <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-950 text-slate-400 border border-slate-800">
                {mode === 'mp3' ? `MP3 • ${audio_bitrate} kbps` : `MP4 • ${video_quality}`}
              </span>
              {statusBadge}
            </div>
          </div>
        </div>

        {/* Action Buttons */}
        <div className="flex items-center gap-1 shrink-0">
          {status === 'completed' && output_path && (
            <button
              type="button"
              onClick={handleOpenFolder}
              title="Open enclosing folder"
              className="p-1.5 hover:bg-slate-800 text-slate-400 hover:text-emerald-400 rounded-lg transition-colors"
            >
              <FolderOpen className="w-4 h-4" />
            </button>
          )}

          {(status === 'error' || status === 'cancelled') && (
            <button
              type="button"
              onClick={() => onRetry(task_id)}
              title="Retry download"
              className="p-1.5 hover:bg-slate-800 text-slate-400 hover:text-indigo-400 rounded-lg transition-colors"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          )}

          {['queued', 'downloading', 'compressing_mp3'].includes(status) ? (
            <button
              type="button"
              onClick={() => onCancel(task_id)}
              title="Cancel download"
              className="p-1.5 hover:bg-slate-800 text-slate-400 hover:text-rose-400 rounded-lg transition-colors"
            >
              <XCircle className="w-4 h-4" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => onRemove(task_id)}
              title="Remove from list"
              className="p-1.5 hover:bg-slate-800 text-slate-400 hover:text-slate-200 rounded-lg transition-colors"
            >
              <Trash2 className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Progress Track & Rate Details */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-[11px] font-mono text-slate-400">
          <div>
            {status === 'downloading' && (
              <span>
                {formatBytes(downloaded_bytes)}
                {total_bytes ? ` / ${formatBytes(total_bytes)}` : ''}
              </span>
            )}
            {status === 'compressing_mp3' && (
              <span className="text-purple-400">Encoding audio stream...</span>
            )}
            {status === 'completed' && (
              <span className="text-emerald-400">Finished ({formatBytes(downloaded_bytes || total_bytes)})</span>
            )}
            {status === 'error' && (
              <span className="text-rose-400 font-sans">{error_message || 'Download failed.'}</span>
            )}
          </div>

          <div className="flex items-center gap-3">
            {status === 'downloading' && speed_bps && (
              <span>{formatSpeed(speed_bps)}</span>
            )}
            {status === 'downloading' && eta_seconds !== null && eta_seconds !== undefined && (
              <span>ETA {eta_seconds}s</span>
            )}
            <span className="font-bold text-slate-200">
              {progress_percent.toFixed(0)}%
            </span>
          </div>
        </div>

        {/* Progress Bar */}
        <div className="w-full bg-slate-950 rounded-full h-2 overflow-hidden border border-slate-800/80">
          <div
            className={`h-full rounded-full transition-all duration-200 ease-out ${progressBarClass}`}
            style={{ width: `${Math.min(100, Math.max(0, progress_percent))}%` }}
          />
        </div>
      </div>
    </div>
  );
};
