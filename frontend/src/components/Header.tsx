import React, { useEffect, useState } from 'react';
import {
  Download,
  Loader2,
  Moon,
  Settings,
  Sun,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { api, getAuthToken } from '../services/api';
import { useTheme } from '../hooks/useTheme';
import { useTranslation } from '../hooks/useTranslation';
import { EngineStatusResponse } from '../types';

interface HeaderProps {
  isConnected: boolean;
  onOpenSettings?: () => void;
}

export const Header: React.FC<HeaderProps> = ({ isConnected, onOpenSettings }) => {
  const { theme, toggleTheme } = useTheme();
  const { t, language, setLanguage } = useTranslation();

  const [engineStatus, setEngineStatus] = useState<EngineStatusResponse | null>(null);
  const [isUpdating, setIsUpdating] = useState<boolean>(false);

  // Poll or check for yt-dlp engine status on mount
  useEffect(() => {
    let isMounted = true;

    const performEngineCheck = async () => {
      if (!getAuthToken()) return;
      try {
        const result = await api.getEngineStatus();
        if (isMounted) {
          setEngineStatus(result);
        }
      } catch (err) {
        console.debug('Engine check note:', err);
      }
    };

    performEngineCheck();

    return () => {
      isMounted = false;
    };
  }, [isConnected]);

  const handleUpdateEngine = async () => {
    if (isUpdating) return;
    setIsUpdating(true);

    try {
      const res = await api.updateEngine();
      setEngineStatus({
        current_version: res.latest_version,
        latest_version: res.latest_version,
        status: 'up_to_date',
      });
    } catch (err: any) {
      console.error('Failed applying yt-dlp update:', err);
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
          </div>
        </div>

        {/* Status, Language, Theme & Settings */}
        <div className="flex items-center gap-2 sm:gap-2.5">
          {/* Discrete Engine Health & Version Status Indicator */}
          {engineStatus ? (
            engineStatus.status === 'update_available' ? (
              <button
                type="button"
                onClick={handleUpdateEngine}
                disabled={isUpdating}
                className="inline-flex items-center gap-1.5 px-3 py-1 text-xs font-medium text-amber-700 dark:text-amber-300 hover:text-amber-800 dark:hover:text-white bg-amber-50 dark:bg-amber-500/10 hover:bg-amber-100 dark:hover:bg-amber-500/20 active:scale-95 border border-amber-200 dark:border-amber-500/30 rounded-full transition-all shadow-sm"
                title={`Dostępna nowa wersja silnika: ${engineStatus.latest_version || ''}`}
              >
                {isUpdating ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400 animate-spin" />
                    <span>{t('header.engineUpdating') || 'Aktualizacja silnika...'}</span>
                  </>
                ) : (
                  <>
                    <span className="w-2 h-2 rounded-full bg-amber-500 animate-pulse" />
                    <span>{t('header.engineUpdateAvailable') || 'Dostępna nowa wersja silnika'}</span>
                    <span className="font-semibold underline ml-1">{t('header.engineUpdateAction') || 'Aktualizuj silnik'}</span>
                  </>
                )}
              </button>
            ) : (
              <span
                className="inline-flex items-center gap-1.5 text-xs text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-200 dark:border-emerald-500/25 px-2.5 sm:px-3 py-1 rounded-full font-medium"
                title={`Wersja silnika yt-dlp: ${engineStatus.current_version}`}
              >
                <span className="w-2 h-2 rounded-full bg-emerald-500 dark:bg-emerald-400" />
                <span>{t('header.engineStatusUpToDate', { version: engineStatus.current_version }) || `Silnik: v${engineStatus.current_version} (Aktualny)`}</span>
              </span>
            )
          ) : isConnected ? (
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
