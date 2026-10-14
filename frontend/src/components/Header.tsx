import React from 'react';
import { Download, Settings, ShieldCheck, Wifi, WifiOff } from 'lucide-react';

interface HeaderProps {
  isConnected: boolean;
  onOpenSettings?: () => void;
}

export const Header: React.FC<HeaderProps> = ({ isConnected, onOpenSettings }) => {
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

        {/* Status & Settings */}
        <div className="flex items-center gap-3">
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


