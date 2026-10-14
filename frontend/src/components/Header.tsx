import React, { useEffect, useState } from 'react';
import {
  ArrowUpCircle,
  CheckCircle2,
  Download,
  Loader2,
  Settings,
  ShieldCheck,
  Sparkles,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { api, getAuthToken } from '../services/api';
import { UpdateCheckResult } from '../types';

interface HeaderProps {
  isConnected: boolean;
  onOpenSettings?: () => void;
}

export const Header: React.FC<HeaderProps> = ({ isConnected, onOpenSettings }) => {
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
    <header className="sticky top-0 z-40 border-b border-white/[0.08] bg-[#030712]/70 backdrop-blur-2xl px-6 py-3.5 transition-all">
      <div className="max-w-6xl mx-auto flex items-center justify-between">
        {/* Brand & Identity */}
        <div className="flex items-center gap-3.5">
          <div className="relative group">
            <div className="absolute -inset-1 rounded-2xl bg-gradient-to-r from-blue-600 via-indigo-600 to-violet-600 opacity-70 blur-md group-hover:opacity-100 transition-all duration-300" />
            <div className="relative w-10 h-10 rounded-xl bg-gradient-to-tr from-blue-600 to-violet-600 flex items-center justify-center text-white shadow-inner border border-white/20">
              <Download className="w-5 h-5 text-white" />
            </div>
          </div>

          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm sm:text-base font-semibold text-white tracking-tight">
                Glassmorphism Downloader
              </h1>
              <span className="text-[10px] font-mono font-medium px-2 py-0.5 rounded-full bg-white/[0.06] text-white/80 border border-white/10 shadow-sm">
                v1.0.0
              </span>
            </div>
            <p className="text-[11px] text-slate-400 flex items-center gap-1.5 mt-0.5">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
              <span>OWASP ASVS L2 Hardened Desktop Engine</span>
            </p>
          </div>
        </div>

        {/* Status, Update Badge & Settings */}
        <div className="flex items-center gap-3">
          {/* Non-intrusive Update Notification Badge */}
          {updateInfo?.update_available && (
            <button
              onClick={handleApplyUpdate}
              disabled={isUpdating}
              title={`New yt-dlp release v${updateInfo.latest_version} available (currently active: v${updateInfo.current_version}). Click to download and verify with official SHA-256.`}
              className="inline-flex items-center gap-1.5 px-3 py-1 text-xs font-medium text-blue-300 hover:text-white bg-blue-500/10 hover:bg-blue-500/20 active:scale-95 border border-blue-500/30 rounded-full transition-all duration-200 shadow-[0_0_15px_rgba(59,130,246,0.15)] group"
            >
              {isUpdating ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 text-blue-400 animate-spin" />
                  <span>Verifying SHA-256...</span>
                </>
              ) : updateStatus === 'success' ? (
                <>
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                  <span className="text-emerald-300">yt-dlp Updated!</span>
                </>
              ) : updateStatus === 'error' ? (
                <span className="text-rose-400" title={updateError || 'Update failed'}>
                  Update Failed
                </span>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5 text-blue-400 group-hover:rotate-12 transition-transform" />
                  <span>Update yt-dlp to v{updateInfo.latest_version}</span>
                  <ArrowUpCircle className="w-3 h-3 text-blue-300" />
                </>
              )}
            </button>
          )}

          {isConnected ? (
            <span className="inline-flex items-center gap-2 text-xs text-emerald-300 bg-emerald-500/10 border border-emerald-500/25 px-3 py-1 rounded-full font-medium shadow-[0_0_15px_rgba(16,185,129,0.15)]">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              <Wifi className="w-3.5 h-3.5 text-emerald-400" />
              <span className="hidden sm:inline">Engine Online</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-2 text-xs text-amber-300 bg-amber-500/10 border border-amber-500/25 px-3 py-1 rounded-full font-medium shadow-[0_0_15px_rgba(245,158,11,0.15)]">
              <span className="w-2 h-2 rounded-full bg-amber-400 animate-ping" />
              <WifiOff className="w-3.5 h-3.5 text-amber-400" />
              <span className="hidden sm:inline">Connecting...</span>
            </span>
          )}

          {onOpenSettings && (
            <button
              onClick={onOpenSettings}
              title="Application Settings & DPAPI Security"
              className="p-2 text-slate-300 hover:text-white bg-white/[0.04] hover:bg-white/[0.08] active:scale-95 border border-white/10 hover:border-white/20 rounded-xl transition-all duration-200 shadow-sm backdrop-blur-md"
            >
              <Settings className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>
    </header>
  );
};
