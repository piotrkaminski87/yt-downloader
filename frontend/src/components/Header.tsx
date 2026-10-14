import React, { useEffect, useState } from 'react';
import {
  ArrowUpCircle,
  CheckCircle2,
  Download,
  Loader2,
  Moon,
  Settings,
  ShieldCheck,
  Sparkles,
  Sun,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { api, getAuthToken } from '../services/api';
import { useTheme } from '../hooks/useTheme';
import { useTranslation } from '../hooks/useTranslation';
import { UpdateCheckResult } from '../types';

interface HeaderProps {
  isConnected: boolean;
  onOpenSettings?: () => void;
}

export const Header: React.FC<HeaderProps> = ({ isConnected, onOpenSettings }) => {
  const { theme, toggleTheme } = useTheme();
  const { t, language, setLanguage } = useTranslation();

  const [updateInfo, setUpdateInfo] = useState<UpdateCheckResult | null>(null);
  const [isUpdating, setIsUpdating] = useState<boolean>(false);
  const [updateStatus, setUpdateStatus] = useState<'idle' | 'updating' | 'success' | 'error'>('idle');
  const [updateError, setUpdateError] = useState<string | null>(null);

  // Poll or check for yt-dlp updates on mount
  useEffect(() => {
    let isMounted = true;

    const performUpdateCheck = async () => {
      if (!getAuthToken()) return;
      try {
        const result = await api.checkUpdate();
        if (isMounted) {
          setUpdateInfo(result);
        }
      } catch (err) {
        // Non-intrusive: silent fallback if offline
        console.debug('Update check note:', err);
      }
    };

    performUpdateCheck();

    return () => {
      isMounted = false;
    };
  }, [isConnected]);

  const handleApplyUpdate = async () => {
    if (isUpdating) return;
    setIsUpdating(true);
    setUpdateStatus('updating');
    setUpdateError(null);

    try {
      const res = await api.runUpdate();
      setUpdateStatus('success');
      setUpdateInfo((prev) =>
        prev
          ? {
              ...prev,
              update_available: false,
              current_version: res.latest_version,
            }
          : null
      );
      setTimeout(() => {
        setUpdateStatus('idle');
      }, 4000);
    } catch (err: any) {
      console.error('Failed applying yt-dlp update:', err);
      setUpdateStatus('error');
      setUpdateError(err.message || 'Update failed');
      setTimeout(() => {
        setUpdateStatus('idle');
      }, 5000);
    } finally {
      setIsUpdating(false);
    }
  };

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200 dark:border-white/[0.08] bg-white/80 dark:bg-[#030712]/70 backdrop-blur-2xl px-4 sm:px-6 py-3.5 transition-colors duration-200">
      <div className="max-w-6xl mx-auto flex items-center justify-between">
        {/* Brand & Identity */}
        <div className="flex items-center gap-3.5">
          <div className="relative group">
            <div className="absolute -inset-1 rounded-2xl bg-gradient-to-r from-blue-600 via-indigo-600 to-violet-600 opacity-60 dark:opacity-70 blur-md group-hover:opacity-100 transition-all duration-300" />
            <div className="relative w-10 h-10 rounded-xl bg-gradient-to-tr from-blue-600 to-indigo-600 flex items-center justify-center text-white shadow-md border border-white/20">
              <Download className="w-5 h-5 text-white" />
            </div>
          </div>

          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm sm:text-base font-semibold text-slate-900 dark:text-white tracking-tight">
                {t('header.title')}
              </h1>
              <span className="text-[10px] font-mono font-medium px-2 py-0.5 rounded-full bg-slate-100 dark:bg-white/[0.06] text-slate-700 dark:text-white/80 border border-slate-200 dark:border-white/10 shadow-sm">
                {t('common.version')}
              </span>
            </div>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 flex items-center gap-1.5 mt-0.5">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
              <span>{t('header.subtitle')}</span>
            </p>
          </div>
        </div>

        {/* Status, Language, Theme & Settings */}
        <div className="flex items-center gap-2 sm:gap-2.5">
          {/* Non-intrusive Update Notification Badge */}
          {updateInfo?.update_available && (
            <button
              onClick={handleApplyUpdate}
              disabled={isUpdating}
              title={t('header.updateTooltip', {
                latest: updateInfo.latest_version,
                current: updateInfo.current_version,
              })}
              className="inline-flex items-center gap-1.5 px-3 py-1 text-xs font-medium text-blue-600 dark:text-blue-300 hover:text-blue-700 dark:hover:text-white bg-blue-50 dark:bg-blue-500/10 hover:bg-blue-100 dark:hover:bg-blue-500/20 active:scale-95 border border-blue-200 dark:border-blue-500/30 rounded-full transition-all duration-200 shadow-sm group"
            >
              {isUpdating ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 animate-spin" />
                  <span>{t('header.updateVerifying')}</span>
                </>
              ) : updateStatus === 'success' ? (
                <>
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                  <span className="text-emerald-600 dark:text-emerald-300">{t('header.updateSuccess')}</span>
                </>
              ) : updateStatus === 'error' ? (
                <span className="text-rose-600 dark:text-rose-400" title={updateError || 'Update failed'}>
                  {t('header.updateFailed')}
                </span>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 group-hover:rotate-12 transition-transform" />
                  <span className="hidden md:inline">{t('header.updateAvailable', { version: updateInfo.latest_version })}</span>
                  <span className="md:hidden">Update v{updateInfo.latest_version}</span>
                  <ArrowUpCircle className="w-3 h-3 text-blue-600 dark:text-blue-300" />
                </>
              )}
            </button>
          )}

          {/* Engine Online Status Badge */}
          {isConnected ? (
            <span className="inline-flex items-center gap-1.5 text-xs text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-200 dark:border-emerald-500/25 px-2.5 sm:px-3 py-1 rounded-full font-medium">
              <span className="w-2 h-2 rounded-full bg-emerald-500 dark:bg-emerald-400 animate-pulse" />
              <Wifi className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
              <span className="hidden sm:inline">{t('common.engineOnline')}</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-xs text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-500/10 border border-amber-200 dark:border-amber-500/25 px-2.5 sm:px-3 py-1 rounded-full font-medium">
              <span className="w-2 h-2 rounded-full bg-amber-500 dark:bg-amber-400 animate-ping" />
              <WifiOff className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" />
              <span className="hidden sm:inline">{t('common.connecting')}</span>
            </span>
          )}

          {/* Language Selector (EN / PL) */}
          <div className="flex items-center bg-slate-100 dark:bg-white/[0.04] border border-slate-200 dark:border-white/10 rounded-xl p-0.5" title={t('header.languageSelect')}>
            <button
              type="button"
              onClick={() => setLanguage('en')}
              className={`px-2 py-1 text-[11px] font-semibold rounded-lg transition-all ${
                language === 'en'
                  ? 'bg-white dark:bg-blue-600 text-blue-600 dark:text-white shadow-sm'
                  : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              EN
            </button>
            <button
              type="button"
              onClick={() => setLanguage('pl')}
              className={`px-2 py-1 text-[11px] font-semibold rounded-lg transition-all ${
                language === 'pl'
                  ? 'bg-white dark:bg-blue-600 text-blue-600 dark:text-white shadow-sm'
                  : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              PL
            </button>
          </div>

          {/* Theme Toggle (Dark / Light) */}
          <button
            type="button"
            onClick={toggleTheme}
            title={theme === 'dark' ? t('header.themeToggleLight') : t('header.themeToggleDark')}
            className="p-2 text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white bg-slate-100 hover:bg-slate-200 dark:bg-white/[0.04] dark:hover:bg-white/[0.08] active:scale-95 border border-slate-200 dark:border-white/10 rounded-xl transition-all duration-200 shadow-sm"
          >
            {theme === 'dark' ? (
              <Sun className="w-4 h-4 text-amber-400" />
            ) : (
              <Moon className="w-4 h-4 text-indigo-600" />
            )}
          </button>

          {/* Settings Button */}
          {onOpenSettings && (
            <button
              type="button"
              onClick={onOpenSettings}
              title={t('header.settingsTooltip')}
              className="p-2 text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white bg-slate-100 hover:bg-slate-200 dark:bg-white/[0.04] dark:hover:bg-white/[0.08] active:scale-95 border border-slate-200 dark:border-white/10 rounded-xl transition-all duration-200 shadow-sm"
            >
              <Settings className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>
    </header>
  );
};
