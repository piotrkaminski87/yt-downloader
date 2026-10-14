import React from 'react';
import { Download, Settings, ShieldCheck, Wifi, WifiOff } from 'lucide-react';

interface HeaderProps {
  isConnected: boolean;
  onOpenSettings?: () => void;
}

export const Header: React.FC<HeaderProps> = ({ isConnected, onOpenSettings }) => {
  return (
    <header className="border-b border-slate-800 bg-slate-900/60 backdrop-blur-md sticky top-0 z-30 px-6 py-4">
      <div className="max-w-6xl mx-auto flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-indigo-600 to-violet-500 flex items-center justify-center text-white shadow-lg shadow-indigo-600/30">
            <Download className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-base font-bold text-white tracking-tight">
                YouTube Downloader & Audio Extractor
              </h1>
              <span className="text-[10px] font-mono font-medium px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-700">
                v1.0.0
              </span>
            </div>
            <p className="text-xs text-slate-400 flex items-center gap-1.5 mt-0.5">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
              <span>OWASP ASVS Level 2 Compliant Desktop Engine</span>
            </p>
          </div>
        </div>

        {/* Header Right Actions & Backend Connectivity Status */}
        <div className="flex items-center gap-3">
          {isConnected ? (
            <span className="inline-flex items-center gap-1.5 text-xs text-emerald-400 bg-emerald-950/40 border border-emerald-800/40 px-3 py-1 rounded-full font-medium">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              <Wifi className="w-3.5 h-3.5" />
              Desktop Backend Connected
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-xs text-amber-400 bg-amber-950/40 border border-amber-800/40 px-3 py-1 rounded-full font-medium">
              <span className="w-2 h-2 rounded-full bg-amber-400 animate-ping" />
              <WifiOff className="w-3.5 h-3.5" />
              Connecting to Backend...
            </span>
          )}

          {onOpenSettings && (
            <button
              onClick={onOpenSettings}
              title="Application Settings & DPAPI Security"
              className="p-2 text-slate-400 hover:text-white bg-slate-800/70 hover:bg-slate-700/80 border border-slate-700/60 rounded-xl transition-all flex items-center justify-center shadow-sm"
            >
              <Settings className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>
    </header>
  );
};

