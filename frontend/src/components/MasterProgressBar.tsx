import React from 'react';
import { Activity, Clock, Gauge, XCircle } from 'lucide-react';
import { useTranslation } from '../hooks/useTranslation';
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
  const { t } = useTranslation();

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

  // Status badges and progress bar gradients
  let barGradient = 'from-blue-600 via-indigo-600 to-violet-600';
  let badgeClasses = 'bg-blue-50 dark:bg-blue-500/10 text-blue-700 dark:text-blue-300 border-blue-200 dark:border-blue-500/30';
  let statusText = t('masterProgress.processing');

  if (isAllFinished) {
    if (hasErrors) {
      barGradient = 'from-amber-500 to-rose-500';
      badgeClasses = 'bg-amber-50 dark:bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/30';
      statusText = t('masterProgress.completedWithErrors', { count: failed_files });
    } else {
      barGradient = 'from-emerald-500 to-teal-400';
      badgeClasses = 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/30';
      statusText = t('masterProgress.completed');
    }
  } else if (isActive) {
    barGradient = 'from-blue-600 via-indigo-600 to-cyan-500';
    badgeClasses = 'bg-blue-50 dark:bg-blue-500/10 text-blue-700 dark:text-blue-300 border-blue-200 dark:border-blue-500/30';
    statusText = t('masterProgress.downloading', { active: active_files, queued: queued_files });
  }

  return (
    <div className="sticky top-20 z-30 glass-panel rounded-3xl p-5 sm:p-6 shadow-xl relative overflow-hidden transition-all duration-300 space-y-4 backdrop-blur-2xl">
      {/* Specular Rim Light */}
      <div className="absolute top-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-slate-400/20 dark:via-white/20 to-transparent pointer-events-none" />

      {/* Header Info */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-2xl bg-blue-50 dark:bg-gradient-to-tr dark:from-blue-600/20 dark:to-violet-600/20 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-500/20 shadow-inner">
            <Activity className="w-5 h-5 animate-pulse text-blue-600 dark:text-blue-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white tracking-tight">
                {t('masterProgress.title')}
              </h3>
              <span className={`text-[10px] font-medium px-2.5 py-0.5 rounded-full border ${badgeClasses}`}>
                {statusText}
              </span>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 font-mono">
              {t('masterProgress.progressSummary', {
                completed: completed_files,
                total: total_files,
              })}
              {failed_files > 0 && ` • ${t('masterProgress.failedSummary', { count: failed_files })}`}
            </p>
          </div>
        </div>

        {/* Stats & Actions */}
        <div className="flex items-center gap-3 sm:gap-4 text-xs font-mono">
          {/* Combined Speed */}
          {isActive && (
            <div
              className="glass-pill px-3 py-1.5 rounded-xl flex items-center gap-1.5 text-slate-700 dark:text-slate-300"
              title={t('masterProgress.speedTooltip')}
            >
              <Gauge className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
              <span>{formatSpeed(total_speed_bps)}</span>
            </div>
          )}

          {/* Overall ETA */}
          {isActive && overall_eta_seconds !== null && (
            <div
              className="glass-pill px-3 py-1.5 rounded-xl flex items-center gap-1.5 text-slate-700 dark:text-slate-300"
              title={t('masterProgress.etaTooltip')}
            >
              <Clock className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
              <span>{formatEta(overall_eta_seconds)}</span>
            </div>
          )}

          {/* Cancel All Batch Button */}
          {isActive && (
            <button
              onClick={() => onCancelAll()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-rose-700 dark:text-rose-300 bg-rose-50 dark:bg-rose-500/10 hover:bg-rose-100 dark:hover:bg-rose-500/20 active:scale-95 border border-rose-200 dark:border-rose-500/30 transition-all font-sans font-medium"
            >
              <XCircle className="w-3.5 h-3.5 text-rose-600 dark:text-rose-400" />
              <span>{t('masterProgress.cancelAll')}</span>
            </button>
          )}
        </div>
      </div>

      {/* Progress Bar Container */}
      <div className="space-y-1.5">
        <div className="flex justify-between items-center text-xs font-mono">
          <span className="text-slate-500 dark:text-slate-400">
            {overall_progress_percent.toFixed(1)}%
          </span>
          <span className="text-slate-500 dark:text-slate-400">
            {completed_files} / {total_files}
          </span>
        </div>

        <div className="w-full h-2.5 bg-slate-200 dark:bg-[#030712] rounded-full overflow-hidden border border-slate-300 dark:border-white/[0.08] p-0.5 shadow-inner">
          <div
            className={`h-full rounded-full bg-gradient-to-r ${barGradient} transition-all duration-300 shadow-md`}
            style={{ width: `${Math.min(100, Math.max(0, overall_progress_percent))}%` }}
          />
        </div>
      </div>
    </div>
  );
};
