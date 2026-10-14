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

  // Glassmorphic status badges and progress colors
  let statusBadge = (
    <span className="inline-flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-white/[0.04] text-slate-300 border border-white/10">
      <Clock className="w-3 h-3 text-slate-400" />
      <span>Queued</span>
    </span>
  );

  let progressBarGradient = 'from-blue-600 to-indigo-600';

  if (status === 'downloading') {
    statusBadge = (
      <span className="inline-flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-cyan-500/10 text-cyan-300 border border-cyan-500/30 shadow-[0_0_12px_rgba(6,182,212,0.2)]">
        <Zap className="w-3 h-3 text-cyan-400 animate-pulse" />
        <span>Downloading</span>
      </span>
    );
    progressBarGradient = 'from-cyan-500 via-blue-500 to-indigo-600';
  } else if (status === 'compressing_mp3') {
    statusBadge = (
      <span className="inline-flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-purple-500/10 text-purple-300 border border-purple-500/30 shadow-[0_0_12px_rgba(168,85,247,0.25)] animate-pulse">
        <Music className="w-3 h-3 text-purple-400" />
        <span>Compressing MP3...</span>
      </span>
    );
    progressBarGradient = 'from-purple-500 to-fuchsia-500 animate-pulse-fast';
  } else if (status === 'completed') {
    statusBadge = (
      <span className="inline-flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-emerald-500/10 text-emerald-300 border border-emerald-500/30 shadow-[0_0_12px_rgba(16,185,129,0.2)]">
        <CheckCircle2 className="w-3 h-3 text-emerald-400" />
        <span>Completed</span>
      </span>
    );
    progressBarGradient = 'from-emerald-500 to-teal-400';
  } else if (status === 'error') {
    statusBadge = (
      <span className="inline-flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-rose-500/10 text-rose-300 border border-rose-500/30 shadow-[0_0_12px_rgba(244,63,94,0.2)]">
        <AlertTriangle className="w-3 h-3 text-rose-400" />
        <span>Failed</span>
      </span>
    );
    progressBarGradient = 'from-rose-500 to-red-600';
  } else if (status === 'cancelled') {
    statusBadge = (
      <span className="inline-flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-white/[0.04] text-slate-400 border border-white/10">
        <XCircle className="w-3 h-3 text-slate-500" />
        <span>Cancelled</span>
      </span>
    );
    progressBarGradient = 'from-slate-700 to-slate-800';
  }

  return (
    <div className="glass-panel rounded-2xl p-4 shadow-xl hover:border-white/20 transition-all duration-300 relative overflow-hidden group space-y-3">
      {/* Specular Top Shine */}
      <div className="absolute top-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-white/15 to-transparent pointer-events-none" />

      {/* Top Details Row */}
      <div className="flex items-start justify-between gap-3">
        {/* Thumbnail & Title */}
        <div className="flex items-start gap-3.5 min-w-0">
          <div className="w-16 h-11 rounded-xl bg-[#030712] border border-white/10 overflow-hidden shrink-0 flex items-center justify-center relative shadow-inner">
            {thumbnail ? (
              <img
                src={thumbnail}
                alt="thumbnail"
                className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
                loading="lazy"
              />
            ) : mode === 'mp3' ? (
              <Music className="w-5 h-5 text-blue-400" />
            ) : (
              <Video className="w-5 h-5 text-blue-400" />
            )}
          </div>

          <div className="min-w-0">
            <h4
              className="text-xs sm:text-sm font-semibold text-white truncate tracking-tight"
              title={title || url}
            >
              {title || url}
            </h4>
            <div className="flex items-center gap-2 mt-1">
              {/* Format Badge */}
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-white/[0.05] text-slate-300 border border-white/[0.08]">
                {mode === 'mp3' ? `MP3 • ${audio_bitrate} kbps` : `MP4 • ${video_quality}`}
              </span>
              {statusBadge}
            </div>
          </div>
        </div>

        {/* Action Buttons */}
        <div className="flex items-center gap-1.5 shrink-0">
          {status === 'completed' && output_path && (
            <button
              type="button"
              onClick={handleOpenFolder}
              title="Open enclosing folder"
              className="p-2 glass-pill hover:bg-emerald-500/20 text-slate-400 hover:text-emerald-300 rounded-xl transition-all shadow-sm active:scale-95"
            >
              <FolderOpen className="w-4 h-4" />
            </button>
          )}

          {(status === 'error' || status === 'cancelled') && (
            <button
              type="button"
              onClick={() => onRetry(task_id)}
              title="Retry download"
              className="p-2 glass-pill hover:bg-blue-500/20 text-slate-400 hover:text-blue-300 rounded-xl transition-all shadow-sm active:scale-95"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          )}

          {['queued', 'downloading', 'compressing_mp3'].includes(status) ? (
            <button
              type="button"
              onClick={() => onCancel(task_id)}
              title="Cancel download"
              className="p-2 glass-pill hover:bg-rose-500/20 text-slate-400 hover:text-rose-300 rounded-xl transition-all shadow-sm active:scale-95"
            >
              <XCircle className="w-4 h-4" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => onRemove(task_id)}
              title="Remove from list"
              className="p-2 glass-pill hover:bg-white/[0.08] text-slate-400 hover:text-white rounded-xl transition-all shadow-sm active:scale-95"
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
            <span className="font-bold text-white">
              {progress_percent.toFixed(0)}%
            </span>
          </div>
        </div>

        {/* Progress Bar */}
        <div className="w-full bg-[#030712]/80 rounded-full h-2 overflow-hidden border border-white/[0.08] shadow-inner p-0.5">
          <div
            className={`h-full rounded-full bg-gradient-to-r ${progressBarGradient} transition-all duration-200 ease-out shadow-[0_0_10px_rgba(59,130,246,0.3)]`}
            style={{ width: `${Math.min(100, Math.max(0, progress_percent))}%` }}
          />
        </div>
      </div>
    </div>
  );
};
