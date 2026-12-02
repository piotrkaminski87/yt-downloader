import React, { useEffect, useState, useTransition } from 'react';
import {
  Clock,
  FileQuestion,
  Film,
  FolderOpen,
  Music,
  RotateCcw,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../services/api';
import { HistoryRecord } from '../types';
import { useTranslation } from '../hooks/useTranslation';

interface HistoryListProps {
  onDownloadAgain?: (url: string) => void;
}

function formatBytes(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return '0 MB';
  const mb = bytes / (1024 * 1024);
  if (mb >= 1024) {
    return `${(mb / 1024).toFixed(2)} GB`;
  }
  return `${mb.toFixed(1)} MB`;
}

export const HistoryList: React.FC<HistoryListProps> = ({ onDownloadAgain }) => {
  const { t } = useTranslation();
  const [records, setRecords] = useState<HistoryRecord[]>([]);
  const [totalCount, setTotalCount] = useState<number>(0);
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [, startTransition] = useTransition();

  const loadHistory = async (search: string = '') => {
    try {
      setIsLoading(true);
      const res = await api.getHistory(search);
      setRecords(res.records || []);
      setTotalCount(res.count || 0);
    } catch (err) {
      console.error('Failed to load history:', err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    const timer = setTimeout(() => {
      loadHistory(searchTerm);
    }, 250);
    return () => clearTimeout(timer);
  }, [searchTerm]);

  const handleDeleteItem = async (id: number) => {
    try {
      await api.deleteHistory(id);
      startTransition(() => {
        setRecords((prev) => prev.filter((r) => r.id !== id));
        setTotalCount((prev) => Math.max(0, prev - 1));
      });
    } catch (err) {
      console.error('Failed deleting history item:', err);
    }
  };

  const handleClearAll = async () => {
    if (!window.confirm(t('history.clearConfirm') || 'Czy na pewno chcesz wyczyścić całą historię?')) {
      return;
    }
    try {
      await api.clearHistory();
      setRecords([]);
      setTotalCount(0);
    } catch (err) {
      console.error('Failed clearing history:', err);
    }
  };

  return (
    <div className="space-y-4">
      {/* Controls Bar: Search & Global Actions */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder={t('history.searchPlaceholder') || 'Szukaj w historii...'}
            className="w-full pl-9 pr-9 py-2 text-xs rounded-xl bg-slate-100 dark:bg-white/[0.04] border border-slate-200 dark:border-white/10 text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500/50 transition-all"
          />
          {searchTerm && (
            <button
              type="button"
              onClick={() => setSearchTerm('')}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        <div className="flex items-center justify-between sm:justify-end gap-3">
          <span className="text-xs text-slate-500 dark:text-slate-400 font-mono">
            {t('history.totalRecords', { count: totalCount })}
          </span>

          {records.length > 0 && (
            <button
              type="button"
              onClick={handleClearAll}
              className="px-3 py-1.5 text-xs font-medium rounded-xl border border-red-500/20 text-red-600 dark:text-red-400 hover:bg-red-500/10 active:scale-95 transition-all flex items-center gap-1.5"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>{t('history.clearHistory')}</span>
            </button>
          )}
        </div>
      </div>

      {/* History Items List */}
      {isLoading ? (
        <div className="glass-panel-subtle rounded-3xl p-8 text-center text-xs text-slate-500 dark:text-slate-400 animate-pulse">
          {t('common.loading')}
        </div>
      ) : records.length === 0 ? (
        <div className="glass-panel-subtle rounded-3xl p-12 text-center border border-slate-200 dark:border-white/[0.06] relative overflow-hidden">
          <div className="w-12 h-12 rounded-2xl bg-slate-100 dark:bg-white/[0.03] border border-slate-200 dark:border-white/[0.08] text-slate-400 flex items-center justify-center mx-auto mb-3 shadow-inner">
            <Clock className="w-6 h-6 text-blue-600 dark:text-blue-400" />
          </div>
          <h4 className="text-sm font-medium text-slate-800 dark:text-slate-200">
            {t('history.emptyTitle')}
          </h4>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 max-w-sm mx-auto">
            {t('history.emptyDescription')}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-2.5">
          {records.map((item) => {
            const isMp3 = item.format.toLowerCase() === 'mp3';
            return (
              <div
                key={item.id}
                className="group relative p-3 sm:p-3.5 rounded-2xl border border-slate-200 dark:border-white/[0.08] bg-white/70 dark:bg-[#030712]/60 hover:bg-white/90 dark:hover:bg-[#030712]/90 backdrop-blur-md transition-all duration-200 flex items-center justify-between gap-3 shadow-sm hover:shadow-md"
              >
                {/* Left: Format Icon */}
                <div className="flex items-center gap-3 min-w-0">
                  <div className="relative w-10 h-10 rounded-xl bg-slate-100 dark:bg-white/[0.06] border border-slate-200 dark:border-white/10 flex items-center justify-center shrink-0 text-slate-600 dark:text-slate-300 shadow-sm">
                    {isMp3 ? (
                      <Music className="w-5 h-5 text-indigo-500" />
                    ) : (
                      <Film className="w-5 h-5 text-blue-500" />
                    )}
                  </div>

                  {/* Center: Metadata */}
                  <div className="min-w-0 pr-1 space-y-1">
                    <h4
                      className="text-xs sm:text-sm font-semibold text-slate-900 dark:text-white truncate"
                      title={item.title || item.url}
                    >
                      {item.title || item.url}
                    </h4>

                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400">
                      <span className="px-1.5 py-0.5 rounded text-[10px] font-mono font-medium uppercase bg-slate-200/60 dark:bg-slate-800/80 border border-slate-300/60 dark:border-slate-700/60 text-slate-700 dark:text-slate-300">
                        {item.format} {item.quality ? `• ${item.quality}` : ''}
                      </span>
                      {item.file_size ? (
                        <span>{formatBytes(item.file_size)}</span>
                      ) : null}
                      <span>•</span>
                      <span>{item.downloaded_at}</span>
                    </div>
                  </div>
                </div>

                {/* Right: Actions */}
                <div className="flex items-center gap-1 shrink-0">
                  {/* Show in folder */}
                  {item.file_exists ? (
                    <button
                      type="button"
                      onClick={() => api.openFolder(item.file_path, true)}
                      className="p-2 rounded-xl text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-white/10 transition-colors"
                      title={t('history.showInFolder') || 'Pokaż w folderze'}
                    >
                      <FolderOpen className="w-4 h-4" />
                    </button>
                  ) : (
                    <span
                      className="p-2 rounded-xl text-slate-400/50 dark:text-slate-600 cursor-not-allowed"
                      title={t('history.fileMovedOrDeleted') || 'Plik przeniesiony lub usunięty'}
                    >
                      <FileQuestion className="w-4 h-4" />
                    </span>
                  )}

                  {/* Download again */}
                  {onDownloadAgain && (
                    <button
                      type="button"
                      onClick={() => onDownloadAgain(item.url)}
                      className="p-2 rounded-xl text-blue-600 hover:text-blue-700 dark:text-blue-400 dark:hover:text-blue-300 hover:bg-blue-50 dark:hover:bg-blue-950/40 transition-colors"
                      title={t('history.downloadAgain') || 'Pobierz ponownie'}
                    >
                      <RotateCcw className="w-4 h-4" />
                    </button>
                  )}

                  {/* Delete record from history */}
                  <button
                    type="button"
                    onClick={() => handleDeleteItem(item.id)}
                    className="p-2 rounded-xl text-slate-400 hover:text-red-600 dark:hover:text-red-400 hover:bg-red-50 dark:hover:bg-red-950/30 transition-colors"
                    title={t('history.deleteFromHistory') || 'Usuń z historii'}
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
export default HistoryList;
