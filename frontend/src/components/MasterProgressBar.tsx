import React from 'react';
import { Activity, Clock, Gauge, XCircle } from 'lucide-react';
import { GlobalProgress } from '../types';

interface MasterProgressBarProps {
  progress: GlobalProgress;
  onCancelAll: () => Promise<void>;
}

/**
 * Format bytes per second into human-readable MB/s or KB/s.
 */
function formatSpeed(bytesPerSec: number): string {
  if (!bytesPerSec || bytesPerSec <= 0) return '0.0 MB/s';
  const mbps = bytesPerSec / (1024 * 1024);
  if (mbps >= 0.1) {
    return `${mbps.toFixed(1)} MB/s`;
  }
  const kbps = bytesPerSec / 1024;
  return `${kbps.toFixed(0)} KB/s`;
}

/**
 * Format seconds into friendly mm:ss or hh:mm:ss display.
 */
function formatEta(seconds?: number | null): string {
  if (seconds === null || seconds === undefined || seconds < 0) return '--';
  if (seconds < 60) return `${seconds}s`;
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  if (mins < 60) {
    return `${mins}m ${secs}s`;
  }
  const hours = Math.floor(mins / 60);
  const remMins = mins % 60;
  return `${hours}h ${remMins}m`;
}

export const MasterProgressBar: React.FC<MasterProgressBarProps> = ({
  progress,
  onCancelAll,
}) => {
  const {
    total_files,
    completed_files,
    failed_files,
    active_files,
    queued_files,
    overall_progress_percent,
    total_speed_bps,
    overall_eta_seconds,
  } = progress;

  if (total_files === 0) {
    return null;
  }

  const isAllFinished = completed_files + failed_files === total_files;
  const hasErrors = failed_files > 0;
  const isActive = active_files > 0 || queued_files > 0;

  // Glassmorphic status badges and progress colors
  let barGradient = 'from-blue-500 via-indigo-500 to-violet-500';
  let badgeClasses = 'bg-blue-500/10 text-blue-300 border-blue-500/30 shadow-[0_0_12px_rgba(59,130,246,0.15)]';
  let statusText = 'Processing Batch...';

  if (isAllFinished) {
    if (hasErrors) {
      barGradient = 'from-amber-500 to-rose-500';
      badgeClasses = 'bg-amber-500/10 text-amber-300 border-amber-500/30 shadow-[0_0_12px_rgba(245,158,11,0.15)]';
      statusText = `Batch Completed with ${failed_files} Failed`;
    } else {
      barGradient = 'from-emerald-500 to-teal-400';
      badgeClasses = 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30 shadow-[0_0_12px_rgba(16,185,129,0.15)]';
      statusText = 'Batch Download Complete';
    }
  } else if (isActive) {
    barGradient = 'from-blue-500 via-indigo-500 to-cyan-400';
    badgeClasses = 'bg-blue-500/10 text-blue-300 border-blue-500/30 shadow-[0_0_12px_rgba(59,130,246,0.15)]';
    statusText = `Downloading (${active_files} active, ${queued_files} queued)`;
  }

  return (
    <div className="sticky top-20 z-30 glass-panel rounded-3xl p-5 sm:p-6 shadow-2xl relative overflow-hidden transition-all duration-300 hover:border-white/15 space-y-4 backdrop-blur-2xl">
      {/* Specular Rim Light */}
      <div className="absolute top-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-white/20 to-transparent pointer-events-none" />

      {/* Header Info */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-2xl bg-gradient-to-tr from-blue-600/20 to-violet-600/20 text-blue-400 border border-blue-500/20 shadow-inner">
            <Activity className="w-5 h-5 animate-pulse text-blue-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-semibold text-white tracking-tight">Global Master Progress</h3>
              <span className={`text-[10px] font-medium px-2.5 py-0.5 rounded-full border ${badgeClasses}`}>
                {statusText}
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-0.5 font-mono">
              Completed {completed_files} of {total_files} files
              {failed_files > 0 && ` • ${failed_files} failed`}
            </p>
          </div>
        </div>

        {/* Stats & Actions */}
        <div className="flex items-center gap-3 sm:gap-4 text-xs font-mono">
          {/* Combined Speed */}
          {isActive && (
            <div className="glass-pill px-3 py-1.5 rounded-xl flex items-center gap-1.5 text-slate-300" title="Combined download speed">
              <Gauge className="w-3.5 h-3.5 text-blue-400" />
              <span>{formatSpeed(total_speed_bps)}</span>
            </div>
          )}

          {/* Overall ETA */}
          {isActive && overall_eta_seconds !== null && (
            <div className="glass-pill px-3 py-1.5 rounded-xl flex items-center gap-1.5 text-slate-300" title="Estimated remaining time">
              <Clock className="w-3.5 h-3.5 text-blue-400" />
              <span>ETA {formatEta(overall_eta_seconds)}</span>
            </div>
          )}

          {/* Progress Percent */}
          <span className="text-base font-bold text-white min-w-[3.5rem] text-right">
            {overall_progress_percent.toFixed(1)}%
          </span>

          {/* Cancel All */}
          {isActive && (
            <button
              type="button"
              onClick={onCancelAll}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 border border-rose-500/30 rounded-xl text-xs font-medium transition-all shadow-[0_0_12px_rgba(244,63,94,0.15)] active:scale-95"
            >
              <XCircle className="w-3.5 h-3.5" />
              <span>Cancel All</span>
            </button>
          )}
        </div>
      </div>

      {/* Progress Track */}
      <div className="w-full bg-[#030712]/80 rounded-full h-3 overflow-hidden border border-white/[0.08] p-0.5 shadow-inner">
        <div
          className={`h-full rounded-full bg-gradient-to-r ${barGradient} transition-all duration-300 ease-out shadow-[0_0_15px_rgba(59,130,246,0.4)]`}
          style={{ width: `${Math.min(100, Math.max(0, overall_progress_percent))}%` }}
        />
      </div>
    </div>
  );
};
