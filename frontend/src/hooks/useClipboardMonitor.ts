import { useCallback, useEffect, useRef, useState } from 'react';

export function extractYouTubeUrl(text: string): string | null {
  if (!text || typeof text !== 'string') return null;
  const match = text.match(
    /(?:https?:\/\/)?(?:www\.)?(?:youtube\.com\/(?:watch\?(?:[^\s]*&)?v=[a-zA-Z0-9_-]+[^\s]*|shorts\/[a-zA-Z0-9_-]+|live\/[a-zA-Z0-9_-]+)|youtu\.be\/[a-zA-Z0-9_-]+[^\s]*)/i
  );
  return match ? match[0] : null;
}

export function extractVideoId(url: string): string | null {
  try {
    const clean = url.trim();
    const shortMatch = clean.match(/youtu\.be\/([a-zA-Z0-9_-]{11})/i);
    if (shortMatch) return shortMatch[1];
    const watchMatch = clean.match(/[?&]v=([a-zA-Z0-9_-]{11})/i);
    if (watchMatch) return watchMatch[1];
    const shortsMatch = clean.match(/(?:shorts|live)\/([a-zA-Z0-9_-]{11})/i);
    if (shortsMatch) return shortsMatch[1];
  } catch {
    // ignore
  }
  return null;
}

export interface UseClipboardMonitorProps {
  enabled?: boolean;
  queuedUrls?: string[];
  onDetected?: (url: string) => void;
  autoFill?: boolean;
}

export interface UseClipboardMonitorReturn {
  detectedUrl: string | null;
  dismiss: (url?: string) => void;
  accept: () => void;
  clearDetected: () => void;
}

export const useClipboardMonitor = ({
  enabled = true,
  queuedUrls = [],
  onDetected,
  autoFill = false,
}: UseClipboardMonitorProps = {}): UseClipboardMonitorReturn => {
  const [detectedUrl, setDetectedUrl] = useState<string | null>(null);
  const lastReadTextRef = useRef<string>('');
  const dismissedSetRef = useRef<Set<string>>(new Set());
  const queuedUrlsRef = useRef<string[]>(queuedUrls);

  useEffect(() => {
    queuedUrlsRef.current = queuedUrls;
  }, [queuedUrls]);

  const dismiss = useCallback((urlToDismiss?: string) => {
    const target = urlToDismiss || detectedUrl;
    if (target) {
      const vid = extractVideoId(target) || target;
      dismissedSetRef.current.add(vid);
    }
    setDetectedUrl(null);
  }, [detectedUrl]);

  const accept = useCallback(() => {
    if (detectedUrl) {
      const vid = extractVideoId(detectedUrl) || detectedUrl;
      dismissedSetRef.current.add(vid);
      if (onDetected) {
        onDetected(detectedUrl);
      }
      setDetectedUrl(null);
    }
  }, [detectedUrl, onDetected]);

  const clearDetected = useCallback(() => {
    setDetectedUrl(null);
  }, []);

  const checkClipboard = useCallback(async () => {
    if (!enabled) return;
    if (typeof navigator === 'undefined' || !navigator.clipboard?.readText) return;

    try {
      const rawText = await navigator.clipboard.readText();
      const text = rawText ? rawText.trim() : '';
      if (!text || text === lastReadTextRef.current) return;
      lastReadTextRef.current = text;

      const ytUrl = extractYouTubeUrl(text);
      if (!ytUrl) return;

      const vidId = extractVideoId(ytUrl) || ytUrl;
      if (dismissedSetRef.current.has(vidId)) return;

      const currentQueued = queuedUrlsRef.current;
      const isAlreadyQueued = currentQueued.some((q) => {
        const qVid = extractVideoId(q);
        return (qVid && qVid === vidId) || q.includes(ytUrl);
      });

      if (isAlreadyQueued) return;

      if (autoFill && onDetected) {
        dismissedSetRef.current.add(vidId);
        onDetected(ytUrl);
        setDetectedUrl(null);
      } else {
        setDetectedUrl(ytUrl);
      }
    } catch {
      // Browser or OS clipboard access denied / window unfocused
    }
  }, [enabled, autoFill, onDetected]);

  useEffect(() => {
    if (!enabled) {
      setDetectedUrl(null);
      return;
    }

    const handleFocus = () => {
      checkClipboard();
    };

    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        checkClipboard();
      }
    };

    window.addEventListener('focus', handleFocus);
    document.addEventListener('visibilitychange', handleVisibility);

    // Initial check on mount
    checkClipboard();

    // Subtle background polling when window has focus
    const intervalId = setInterval(() => {
      if (typeof document !== 'undefined' && document.hasFocus && document.hasFocus()) {
        checkClipboard();
      }
    }, 2500);

    return () => {
      window.removeEventListener('focus', handleFocus);
      document.removeEventListener('visibilitychange', handleVisibility);
      clearInterval(intervalId);
    };
  }, [enabled, checkClipboard]);

  return {
    detectedUrl,
    dismiss,
    accept,
    clearDetected,
  };
};

