import React, { useState } from 'react';
import { Clock, Inbox, Layers, Sparkles, X } from 'lucide-react';
import { BulkUrlInput } from './components/BulkUrlInput';
import { DownloadItemCard } from './components/DownloadItemCard';
import { Header } from './components/Header';
import { HistoryList } from './components/HistoryList';
import { MasterProgressBar } from './components/MasterProgressBar';
import { SettingsModal } from './components/SettingsModal';
import { useDownloadManager } from './hooks/useDownloadManager';
import { useClipboardMonitor } from './hooks/useClipboardMonitor';
import { useTranslation } from './hooks/useTranslation';
import { api } from './services/api';
import { DownloadMode } from './types';

export const App: React.FC = () => {
  const { t } = useTranslation();
  const {
    tasks,
    globalProgress,
    isConnected,
    enqueueBatch,
    cancelTask,
    cancelAll,
    retryTask,
    pauseTask,
    resumeTask,
    removeTaskFromView,
  } = useDownloadManager();

  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [isSettingsOpen, setIsSettingsOpen] = useState<boolean>(false);
  const [insertedUrl, setInsertedUrl] = useState<string | null>(null);
  const [isClipboardMonitorEnabled, setIsClipboardMonitorEnabled] = useState<boolean>(true);
  const [activeTab, setActiveTab] = useState<'queue' | 'history'>('queue');

  React.useEffect(() => {
    api
      .getSettings()
      .then((s) => {
        if (s.enable_clipboard_monitor !== undefined) {
          setIsClipboardMonitorEnabled(s.enable_clipboard_monitor);
        }
      })
      .catch(() => {});
  }, []);

  const queuedUrls = React.useMemo(() => tasks.map((t) => t.url), [tasks]);

  const {
    detectedUrl,
    dismiss: dismissClipboard,
    accept: acceptClipboard,
  } = useClipboardMonitor({
    enabled: isClipboardMonitorEnabled,
    queuedUrls,
    onDetected: (url) => {
      setInsertedUrl(url);
    },
    autoFill: false,
  });

  React.useEffect(() => {
    // Sanitize address bar immediately if query params present (OWASP ASVS V13 - Token Leakage)
    if (typeof window !== 'undefined' && window.location.search) {
      window.history.replaceState({}, document.title, window.location.pathname);
    }
  }, []);

  const handleDownloadAll = async (
    rawText: string,
    mode: DownloadMode,
    quality: string,
    outputDir?: string,
    options?: {
      embed_metadata?: boolean;
      normalize_audio?: boolean;
      remove_sponsors?: boolean;
      split_chapters?: boolean;
      embed_chapters?: boolean;
      start_time?: string | null;
      end_time?: string | null;
      folder_template?: any;
      rate_limit_kbps?: number | null;
    }
  ) => {
    setIsSubmitting(true);
    try {
      await enqueueBatch(rawText, mode, quality, outputDir, options);
    } catch (err) {
      console.error('Failed submitting batch download:', err);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-[#030712] text-slate-900 dark:text-slate-100 flex flex-col relative selection:bg-blue-600 selection:text-white transition-colors duration-200">
      {/* Top Ambient Glow Aura */}
      <div className="absolute top-0 left-1/2 -translate-x-1/2 w-[900px] h-[450px] bg-gradient-to-b from-blue-600/10 dark:from-blue-600/15 via-indigo-600/5 dark:via-indigo-600/10 to-transparent blur-[120px] pointer-events-none -z-10" />

      {/* Floating Header */}
      <Header
        isConnected={isConnected}
        onOpenSettings={() => setIsSettingsOpen(true)}
      />

      <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 py-8 sm:py-10 space-y-10 relative">
        {/* Professional Hero Section */}
        <section className="text-center pt-2 sm:pt-4 pb-2 space-y-3.5 relative">
          {/* Editorial Headline */}
          <h1 className="text-3xl sm:text-5xl md:text-6xl font-serif text-slate-900 dark:text-white tracking-tight leading-[1.1] select-none">
            {t('hero.titlePrefix')} <br />
            <span className="text-transparent bg-clip-text bg-gradient-to-r from-blue-600 via-indigo-600 to-violet-600 dark:from-white dark:via-slate-100 dark:to-slate-300">
              {t('hero.titleHighlight')}
            </span>
          </h1>

          {/* Subheading */}
          <p className="text-lg sm:text-2xl font-serif italic text-blue-600 dark:text-blue-300/90 select-none">
            {t('hero.subtitle')}
          </p>

          {/* Clean Desktop Description */}
          <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 max-w-xl mx-auto leading-relaxed pt-0.5">
            {t('hero.description')}
          </p>
        </section>

        {/* Bulk Input Card */}
        <section>
          <BulkUrlInput
            onDownloadAll={handleDownloadAll}
            isSubmitting={isSubmitting}
            externalUrl={insertedUrl}
            onClearExternalUrl={() => setInsertedUrl(null)}
          />
        </section>

        {/* Global Progress Bar (Pinned when tasks exist) */}
        {tasks.length > 0 && (
          <section>
            <MasterProgressBar
              progress={globalProgress}
              onCancelAll={cancelAll}
            />
          </section>
        )}

        {/* Tasks Queue & History Stream */}
        <section className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-1.5 p-1 bg-slate-200/60 dark:bg-slate-800/60 rounded-2xl w-fit">
              <button
                type="button"
                onClick={() => setActiveTab('queue')}
                className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold transition-all duration-200 ${
                  activeTab === 'queue'
                    ? 'bg-white dark:bg-slate-900 text-blue-600 dark:text-blue-400 shadow-sm'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                <Layers className="w-3.5 h-3.5" />
                <span>{t('history.navQueue')} ({tasks.length})</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('history')}
                className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold transition-all duration-200 ${
                  activeTab === 'history'
                    ? 'bg-white dark:bg-slate-900 text-blue-600 dark:text-blue-400 shadow-sm'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                <Clock className="w-3.5 h-3.5" />
                <span>{t('history.navHistory')}</span>
              </button>
            </div>

            {activeTab === 'queue' && tasks.length > 0 && (
              <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400 font-mono">
                <span className="text-emerald-600 dark:text-emerald-400">
                  {t('queue.completedCount', { count: globalProgress.completed_files })}
                </span>
                <span>•</span>
                <span className="text-blue-600 dark:text-blue-400">
                  {t('queue.activeCount', { count: globalProgress.active_files })}
                </span>
                <span>•</span>
                <span>
                  {t('queue.queuedCount', { count: globalProgress.queued_files })}
                </span>
              </div>
            )}
          </div>

          {activeTab === 'queue' ? (
            tasks.length === 0 ? (
              <div className="glass-panel-subtle rounded-3xl p-12 text-center border border-slate-200 dark:border-white/[0.06] relative overflow-hidden">
                <div className="w-12 h-12 rounded-2xl bg-slate-100 dark:bg-white/[0.03] border border-slate-200 dark:border-white/[0.08] text-slate-400 flex items-center justify-center mx-auto mb-3 shadow-inner">
                  <Inbox className="w-6 h-6 text-blue-600 dark:text-blue-400" />
                </div>
                <h4 className="text-sm font-medium text-slate-800 dark:text-slate-200">
                  {t('queue.emptyTitle')}
                </h4>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 max-w-sm mx-auto">
                  {t('queue.emptyDescription')}
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-3">
                {tasks.map((task) => (
                  <DownloadItemCard
                    key={task.task_id}
                    task={task}
                    onCancel={cancelTask}
                    onRetry={retryTask}
                    onRemove={removeTaskFromView}
                    onPause={pauseTask}
                    onResume={resumeTask}
                  />
                ))}
              </div>
            )
          ) : (
            <HistoryList
              onDownloadAgain={(url) => {
                setInsertedUrl(url);
                window.scrollTo({ top: 0, behavior: 'smooth' });
              }}
            />
          )}
        </section>
      </main>

      {/* Subtle Clipboard URL Auto-Detection Floating Prompt */}
      {detectedUrl && (
        <aside
          aria-live="polite"
          className="fixed bottom-6 right-6 z-50 max-w-sm sm:max-w-md w-[calc(100%-3rem)] transition-all animate-in fade-in slide-in-from-bottom-5 duration-300"
        >
          <div className="p-4 rounded-2xl border border-blue-500/30 dark:border-blue-400/20 shadow-2xl bg-white/95 dark:bg-slate-900/95 backdrop-blur-xl flex items-start gap-3.5">
            <div className="p-2.5 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 shrink-0">
              <Sparkles className="w-5 h-5" />
            </div>
            <div className="flex-1 min-w-0 pr-1">
              <h4 className="text-xs font-semibold text-slate-900 dark:text-white">
                {t('clipboard.detectedTitle')}
              </h4>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate mt-0.5" title={detectedUrl}>
                {detectedUrl}
              </p>
              <div className="flex items-center gap-2 mt-2.5">
                <button
                  type="button"
                  onClick={acceptClipboard}
                  className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium shadow-sm transition-colors active:scale-95"
                >
                  {t('clipboard.insert')}
                </button>
                <button
                  type="button"
                  onClick={() => dismissClipboard()}
                  className="px-2.5 py-1.5 rounded-lg text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-white/5 text-xs transition-colors"
                >
                  {t('clipboard.dismiss')}
                </button>
              </div>
            </div>
            <button
              type="button"
              onClick={() => dismissClipboard()}
              className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 rounded-lg"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </aside>
      )}

      {/* Settings Modal (DPAPI Encrypted) */}
      <SettingsModal
        isOpen={isSettingsOpen}
        onClose={() => setIsSettingsOpen(false)}
      />

      {/* Application Footer */}
      <footer className="border-t border-slate-200 dark:border-white/[0.06] py-5 px-6 text-center text-xs text-slate-500 dark:text-slate-400 font-medium">
        <p>Youtube Downloader | Piotr Kamiński 2026</p>
      </footer>
    </div>
  );
};

export default App;
