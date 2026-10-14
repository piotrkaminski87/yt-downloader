import React, { useState } from 'react';
import { Inbox, Layers } from 'lucide-react';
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
    <div className="min-h-screen bg-slate-950 flex flex-col">
      <Header
        isConnected={isConnected}
        onOpenSettings={() => setIsSettingsOpen(true)}
      />

      <main className="flex-1 max-w-6xl w-full mx-auto px-6 py-8 space-y-8">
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

        {/* Tasks Stream Section */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
              <Layers className="w-4 h-4 text-indigo-400" />
              Download Queue ({tasks.length})
            </h3>

            {tasks.length > 0 && (
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <span>{globalProgress.completed_files} completed</span>
                <span>•</span>
                <span>{globalProgress.active_files} in progress</span>
                <span>•</span>
                <span>{globalProgress.queued_files} queued</span>
              </div>
            )}
          </div>

          {tasks.length === 0 ? (
            <div className="border border-dashed border-slate-800 rounded-2xl p-12 text-center bg-slate-900/40">
              <div className="w-12 h-12 rounded-2xl bg-slate-800/80 text-slate-400 flex items-center justify-center mx-auto mb-3">
                <Inbox className="w-6 h-6" />
              </div>
              <h4 className="text-sm font-medium text-slate-300">No downloads in queue</h4>
              <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
                Paste one or multiple YouTube links above and click Download All to start downloading video or converting to MP3.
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

      {/* Footer */}
      <footer className="border-t border-slate-800/80 py-4 px-6 text-center text-xs text-slate-500">
        <p>
          YouTube Downloader & Audio Extractor • Python 3.12 + FastAPI + yt-dlp + React 19 + PyWebView
        </p>
      </footer>
    </div>
  );
};

export default App;
