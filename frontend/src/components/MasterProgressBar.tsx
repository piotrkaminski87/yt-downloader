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
 * Format seconds into a friendly mm:ss or hh:mm:ss display.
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

  // Determine master progress color state
  let barColorClass = 'bg-indigo-600';
  let badgeColorClass = 'bg-indigo-950 text-indigo-300 border-indigo-800';
  let statusText = 'Processing Batch...';

  if (isAllFinished) {
    if (hasErrors) {
      barColorClass = 'bg-amber-500';
      badgeColorClass = 'bg-amber-950 text-amber-300 border-amber-800';
      statusText = `Batch Completed with ${failed_files} Failed`;
    } else {
      barColorClass = 'bg-emerald-500';
      badgeColorClass = 'bg-emerald-950 text-emerald-300 border-emerald-800';
      statusText = 'Batch Download Complete';
    }
  } else if (isActive) {
    barColorClass = 'bg-indigo-500';
    badgeColorClass = 'bg-indigo-950 text-indigo-300 border-indigo-800';
    statusText = `Downloading (${active_files} active, ${queued_files} queued)`;
  }

  return (
    <div className="sticky top-4 z-20 bg-slate-900/95 backdrop-blur-md border border-slate-800 rounded-2xl p-5 shadow-2xl space-y-4">
      {/* Header Info */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-slate-800 rounded-xl text-indigo-400">
            <Activity className="w-5 h-5 animate-pulse" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-100">Global Batch Progress</h3>
              <span
                className={`text-[10px] font-medium px-2 py-0.5 rounded-full border ${badgeColorClass}`}
              >
                {statusText}
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-0.5">
              Completed {completed_files} of {total_files} files
              {failed_files > 0 && ` • ${failed_files} failed`}
            </p>
          </div>
        </div>

        {/* Stats & Actions */}
        <div className="flex items-center gap-4 text-xs font-mono">
          {/* Speed */}
          {isActive && (
            <div className="flex items-center gap-1.5 text-slate-300" title="Combined download speed">
              <Gauge className="w-4 h-4 text-indigo-400" />
              <span>{formatSpeed(total_speed_bps)}</span>
            </div>
          )}

          {/* ETA */}
          {isActive && overall_eta_seconds !== null && (
            <div className="flex items-center gap-1.5 text-slate-300" title="Batch estimated completion">
              <Clock className="w-4 h-4 text-indigo-400" />
              <span>ETA {formatEta(overall_eta_seconds)}</span>
            </div>
          )}

          {/* Progress Percent */}
          <span className="text-sm font-bold text-slate-100 min-w-[3.5rem] text-right">
            {overall_progress_percent.toFixed(1)}%
          </span>

          {/* Cancel All */}
          {isActive && (
            <button
              type="button"
              onClick={onCancelAll}
              className="inline-flex items-center gap-1.5 px-3 py-1 bg-rose-950/60 hover:bg-rose-900/80 text-rose-300 border border-rose-800/60 rounded-lg text-xs font-medium transition-colors"
            >
              <XCircle className="w-3.5 h-3.5" />
              Cancel All
            </button>
          )}
        </div>
      </div>

      {/* Progress Bar Track */}
      <div className="w-full bg-slate-950 rounded-full h-3 overflow-hidden border border-slate-800/80 p-0.5">
        <div
          className={`h-full rounded-full transition-all duration-300 ease-out ${barColorClass}`}
          style={{ width: `${Math.min(100, Math.max(0, overall_progress_percent))}%` }}
        />
      </div>
    </div>
  );
};
