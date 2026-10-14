import React, { useState } from 'react';
import { ArrowRight, Inbox, Layers, Sliders } from 'lucide-react';
import { BulkUrlInput } from './components/BulkUrlInput';
import { DownloadItemCard } from './components/DownloadItemCard';
import { Header } from './components/Header';
import { MasterProgressBar } from './components/MasterProgressBar';
import { SettingsModal } from './components/SettingsModal';
import { useDownloadManager } from './hooks/useDownloadManager';
import { DownloadMode } from './types';

export const App: React.FC = () => {
  const {
    tasks,
    globalProgress,
    isConnected,
    enqueueBatch,
    cancelTask,
    cancelAll,
    retryTask,
    removeTaskFromView,
  } = useDownloadManager();

  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [isSettingsOpen, setIsSettingsOpen] = useState<boolean>(false);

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
    <div className="min-h-screen bg-[#030712] flex flex-col relative selection:bg-blue-600 selection:text-white">
      {/* Top Ambient Glow Aura matching inspiration screenshot */}
      <div className="absolute top-0 left-1/2 -translate-x-1/2 w-[900px] h-[450px] bg-gradient-to-b from-blue-600/15 via-indigo-600/10 to-transparent blur-[120px] pointer-events-none -z-10" />

      {/* Floating Glass Header */}
      <Header
        isConnected={isConnected}
        onOpenSettings={() => setIsSettingsOpen(true)}
      />

      <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 py-10 space-y-10 relative">
        {/* Hero Section matching the user's inspiration screenshot */}
        <section className="text-center pt-2 sm:pt-6 pb-2 space-y-4 relative">
          {/* Breadcrumb pill */}
          <div className="inline-flex items-center gap-2 px-3.5 py-1 rounded-full bg-white/[0.03] border border-white/[0.08] text-[11px] font-medium text-slate-400 tracking-wide backdrop-blur-md shadow-sm">
            <span>Home</span>
            <span className="text-slate-600">›</span>
            <span>Explore</span>
            <span className="text-slate-600">›</span>
            <span>Landing Page</span>
            <span className="text-slate-600">›</span>
            <span className="text-blue-400">Glassmorphism YouTube Downloader UI</span>
          </div>

          {/* Luxury Editorial Serif Title */}
          <h1 className="text-4xl sm:text-6xl md:text-7xl font-serif text-white tracking-tight leading-[1.08] select-none">
            Glassmorphism YouTube <br />
            <span className="text-transparent bg-clip-text bg-gradient-to-b from-white via-slate-100 to-slate-400">
              Video Downloader UI
            </span>
          </h1>

          {/* Subheading in italic serif */}
          <p className="text-2xl sm:text-3xl md:text-4xl font-serif italic text-blue-300/85 -mt-1 select-none">
            built with AI.
          </p>

          {/* Clean description */}
          <p className="text-xs sm:text-sm text-slate-400 max-w-xl mx-auto leading-relaxed pt-1">
            A YouTube video downloader UI with glassmorphism design, real-time URL validation,
            format selection, and smooth CSS animations.
          </p>

          {/* Hero Action Buttons */}
          <div className="flex flex-wrap items-center justify-center gap-3 pt-3">
            <button
              onClick={() => {
                const el = document.querySelector('textarea');
                el?.focus();
              }}
              className="glass-button-glow inline-flex items-center gap-2 px-7 py-2.5 rounded-full text-xs font-semibold text-white tracking-wide transition-all duration-300 active:scale-95 shadow-lg shadow-blue-600/30"
            >
              <span>Build yours free</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>

            <button
              onClick={() => setIsSettingsOpen(true)}
              className="glass-pill hover:bg-white/[0.08] inline-flex items-center gap-2 px-5 py-2.5 rounded-full text-xs font-medium text-slate-300 hover:text-white transition-all duration-300 active:scale-95 shadow-sm"
            >
              <Sliders className="w-3.5 h-3.5 text-blue-400" />
              <span>Remix / Preferences</span>
            </button>
          </div>

          {/* Micro Tagline */}
          <div className="flex flex-wrap items-center justify-center gap-x-3.5 gap-y-1.5 pt-2 text-[11px] text-slate-500 font-mono">
            <span>Free to start</span>
            <span>•</span>
            <span>You own the code</span>
            <span>•</span>
            <span>Export to GitHub</span>
            <span>•</span>
            <span>No card required</span>
          </div>
        </section>

        {/* Bulk Input Card */}
        <section>
          <BulkUrlInput
            onDownloadAll={handleDownloadAll}
            isSubmitting={isSubmitting}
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

        {/* Tasks Queue Stream */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2 tracking-tight">
              <Layers className="w-4 h-4 text-blue-400" />
              <span>Download Queue ({tasks.length})</span>
            </h3>

            {tasks.length > 0 && (
              <div className="flex items-center gap-2 text-xs text-slate-400 font-mono">
                <span className="text-emerald-400">{globalProgress.completed_files} completed</span>
                <span>•</span>
                <span className="text-blue-400">{globalProgress.active_files} active</span>
                <span>•</span>
                <span>{globalProgress.queued_files} queued</span>
              </div>
            )}
          </div>

          {tasks.length === 0 ? (
            <div className="glass-panel-subtle rounded-3xl p-12 text-center border border-white/[0.06] relative overflow-hidden">
              <div className="w-12 h-12 rounded-2xl bg-white/[0.03] border border-white/[0.08] text-slate-400 flex items-center justify-center mx-auto mb-3 shadow-inner">
                <Inbox className="w-6 h-6 text-blue-400" />
              </div>
              <h4 className="text-sm font-medium text-slate-200">No active downloads in queue</h4>
              <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
                Paste YouTube links above and click Download All to extract high-fidelity MP4 or compressed MP3 audio.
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
                />
              ))}
            </div>
          )}
        </section>
      </main>

      {/* Settings Modal (DPAPI Encrypted) */}
      <SettingsModal
        isOpen={isSettingsOpen}
        onClose={() => setIsSettingsOpen(false)}
      />

      {/* Glassmorphic Footer */}
      <footer className="border-t border-white/[0.06] py-6 px-6 text-center text-xs text-slate-500 font-mono">
        <p>
          Glassmorphism YouTube Downloader UI • Python 3.12 + FastAPI + yt-dlp + React 19 + PyWebView
        </p>
      </footer>
    </div>
  );
};

export default App;
