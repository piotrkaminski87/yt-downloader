import {
  AppSettings,
  BandwidthLimitResponse,
  BatchCreateTasksRequest,
  BatchCreateTasksResponse,
  BatchPreviewResponse,
  DiskSpaceResponse,
  SanitizeUrlsResponse,
  TaskListResponse,
  TaskProgress,
  PowerActionResponse,
  PreviewItem,
  EngineStatusResponse,
  UpdateAppSettingsRequest,
  UpdateCheckResult,
  UpdateRunResult,
  CheckDuplicateResponse,
  HistoryListResponse,
} from '../types';

declare global {
  interface Window {
    __APP_TOKEN__?: string;
    __APP_PORT__?: number;
    pywebview?: {
      api?: {
        select_folder: (initialPath?: string) => Promise<string | null>;
        open_folder: (path: string) => Promise<boolean>;
        get_auth_token: () => Promise<string>;
      };
    };
  }
}

// Self-executing token extraction & immediate URL scrubbing (OWASP ASVS V13 - Token Leakage)
if (typeof window !== 'undefined') {
  const params = new URLSearchParams(window.location.search);
  const urlToken = params.get('token');
  const portStr = params.get('port');
  if (urlToken) {
    sessionStorage.setItem('yt_app_token', urlToken);
    localStorage.setItem('yt_app_token', urlToken);
    window.__APP_TOKEN__ = urlToken;
  }
  if (portStr) {
    const port = parseInt(portStr, 10);
    if (!isNaN(port) && port > 0) {
      sessionStorage.setItem('yt_app_port', port.toString());
      window.__APP_PORT__ = port;
    }
  }
  if (urlToken || portStr) {
    window.history.replaceState({}, document.title, window.location.pathname);
  }
}

/**
 * Resolve the per-session token from PyWebView injection, URL parameters, or local storage.
 */
export function getAuthToken(): string {
  if (typeof window !== 'undefined') {
    if (window.__APP_TOKEN__) {
      return window.__APP_TOKEN__;
    }
    const token =
      sessionStorage.getItem('yt_app_token') ||
      localStorage.getItem('yt_app_token') ||
      '';
    if (token) {
      window.__APP_TOKEN__ = token;
      return token;
    }
  }

  return '';
}

/**
 * Resolve the loopback port for the backend server.
 */
export function getBackendPort(): number {
  if (typeof window !== 'undefined') {
    if (window.__APP_PORT__) {
      return window.__APP_PORT__;
    }
    const portVal =
      sessionStorage.getItem('yt_app_port') ||
      localStorage.getItem('yt_app_port');
    if (portVal) {
      const parsed = parseInt(portVal, 10);
      if (!isNaN(parsed) && parsed > 0) {
        window.__APP_PORT__ = parsed;
        return parsed;
      }
    }
  }
  return 8000;
}

/**
 * Resolve base URL for REST API calls.
 */
export function getApiBaseUrl(): string {
  if (typeof window === 'undefined') return '';
  const port = getBackendPort();

  // If running on Vite dev server (port 5173), target the actual backend port directly
  if (window.location.port === '5173') {
    if (port && port !== 5173) {
      return `http://127.0.0.1:${port}`;
    }
    return ''; // Uses Vite proxy
  }

  const protocol = window.location.protocol === 'https:' ? 'https:' : 'http:';
  return `${protocol}//127.0.0.1:${port}`;
}

/**
 * Resolve WebSocket stream URL with authentication token.
 */
export function getWebSocketUrl(): string {
  const token = getAuthToken();
  const port = getBackendPort();

  if (typeof window !== 'undefined' && window.location.port === '5173') {
    if (port && port !== 5173) {
      return `ws://127.0.0.1:${port}/ws/progress?token=${encodeURIComponent(token)}`;
    }
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${protocol}//127.0.0.1:5173/ws/progress?token=${encodeURIComponent(token)}`;
  }

  const protocol = typeof window !== 'undefined' && window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//127.0.0.1:${port}/ws/progress?token=${encodeURIComponent(token)}`;
}

/**
 * Core authenticated fetch wrapper enforcing the X-App-Token header.
 */
async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const token = getAuthToken();
  const baseUrl = getApiBaseUrl();
  const url = `${baseUrl}${endpoint}`;

  const headers = new Headers(options.headers || {});
  headers.set('Content-Type', 'application/json');
  if (token) {
    headers.set('X-App-Token', token);
  }

  let response: Response;
  try {
    response = await fetch(url, {
      ...options,
      headers,
    });
  } catch (err: any) {
    // If direct fetch to backend failed on dev server, try fallback to Vite proxy relative path
    if (typeof window !== 'undefined' && window.location.port === '5173' && baseUrl) {
      try {
        const proxyRes = await fetch(endpoint, {
          ...options,
          headers,
        });
        if (!proxyRes.ok) {
          let errDetail = `Request failed with status ${proxyRes.status}`;
          try {
            const errJson = await proxyRes.json();
            if (errJson.detail) {
              errDetail = typeof errJson.detail === 'string' ? errJson.detail : JSON.stringify(errJson.detail);
            }
          } catch {}
          throw new Error(errDetail);
        }
        return (await proxyRes.json()) as T;
      } catch (proxyErr: any) {
        if (proxyErr?.message && !proxyErr.message.includes('Failed to fetch')) {
          throw proxyErr;
        }
      }
    }
    const message = err?.message || 'Network request failed';
    throw new Error(message);
  }

  if (!response.ok) {
    let errorDetail = `Request failed with status ${response.status}`;
    try {
      const errJson = await response.json();
      if (errJson.detail) {
        errorDetail = typeof errJson.detail === 'string' ? errJson.detail : JSON.stringify(errJson.detail);
      }
    } catch {
      // Non-JSON error response
    }
    throw new Error(errorDetail);
  }

  return response.json() as Promise<T>;
}

export const api = {
  /**
   * Bulk link extraction and deduplication.
   */
  async sanitizeUrls(raw_text: string): Promise<SanitizeUrlsResponse> {
    return request<SanitizeUrlsResponse>('/api/sanitize-urls', {
      method: 'POST',
      body: JSON.stringify({ raw_text }),
    });
  },

  /**
   * Enqueue a batch of YouTube downloads.
   */
  async enqueueBatch(data: BatchCreateTasksRequest): Promise<BatchCreateTasksResponse> {
    return request<BatchCreateTasksResponse>('/api/tasks/batch', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  },

  /**
   * Fetch all active and completed tasks.
   */
  async fetchTasks(): Promise<TaskListResponse> {
    return request<TaskListResponse>('/api/tasks');
  },

  /**
   * Cancel an individual task by ID.
   */
  async cancelTask(taskId: string): Promise<{ cancelled: boolean; message: string }> {
    return request<{ cancelled: boolean; message: string }>(`/api/tasks/${taskId}`, {
      method: 'DELETE',
    });
  },

  /**
   * Re-enqueue a failed or cancelled task.
   */
  async retryTask(taskId: string): Promise<TaskProgress> {
    return request<TaskProgress>(`/api/tasks/${taskId}/retry`, {
      method: 'POST',
    });
  },

  /**
   * Pause an active download task preserving chunks.
   */
  async pauseTask(taskId: string): Promise<TaskProgress> {
    return request<TaskProgress>(`/api/tasks/${taskId}/pause`, {
      method: 'POST',
    });
  },

  /**
   * Resume a paused download task.
   */
  async resumeTask(taskId: string): Promise<TaskProgress> {
    return request<TaskProgress>(`/api/tasks/${taskId}/resume`, {
      method: 'POST',
    });
  },

  /**
   * Native Folder Dialog bridge (PyWebView bridge priority + Local REST fallback).
   */
  async selectFolder(initialPath?: string): Promise<string | null> {
    // 1. Primary: PyWebView native bridge if running inside desktop app window
    if (typeof window !== 'undefined' && window.pywebview?.api?.select_folder) {
      try {
        const folder = await window.pywebview.api.select_folder(initialPath);
        if (folder) {
          return folder;
        }
        return null;
      } catch (bridgeErr) {
        console.warn('PyWebView bridge select_folder failed, trying REST endpoint:', bridgeErr);
      }
    }

    // 2. Secondary: REST endpoint fallback (e.g. dev mode in external browser)
    try {
      const endpoint = initialPath
        ? `/api/select-folder?initial_dir=${encodeURIComponent(initialPath)}`
        : '/api/select-folder';
      const res = await request<{
        selected_folder?: string | null;
        selected_path?: string | null;
        cancelled?: boolean;
      }>(endpoint, {
        method: 'POST',
        body: JSON.stringify({ initial_dir: initialPath || null }),
      });
      if (res && (res.selected_folder || res.selected_path)) {
        return res.selected_folder || res.selected_path || null;
      }
    } catch (err) {
      console.warn('REST /api/select-folder failed:', err);
    }

    return null;
  },

  /**
   * Native Open Folder bridge (PyWebView bridge + Local REST fallback).
   */
  async openFolder(folderOrFilePath: string, isFile: boolean = false): Promise<boolean> {
    if (!isFile && typeof window !== 'undefined' && window.pywebview?.api?.open_folder) {
      try {
        const opened = await window.pywebview.api.open_folder(folderOrFilePath);
        if (opened) return true;
      } catch (err) {
        console.debug('PyWebView open_folder note, falling back to REST:', err);
      }
    }

    try {
      const body = isFile
        ? { file_path: folderOrFilePath, path: folderOrFilePath }
        : { path: folderOrFilePath, file_path: folderOrFilePath };
      const res = await request<{ status?: string; opened?: boolean; path?: string }>(
        '/api/open-folder',
        {
          method: 'POST',
          body: JSON.stringify(body),
        }
      );
      return Boolean(res?.opened || res?.status === 'ok');
    } catch (err) {
      console.warn('REST open-folder failed:', err);
      return false;
    }
  },

  /**
   * Query available disk space for target path or default download directory.
   */
  async getDiskSpace(path?: string): Promise<DiskSpaceResponse> {
    const endpoint = path ? `/api/system/disk-space?path=${encodeURIComponent(path)}` : '/api/system/disk-space';
    return request<DiskSpaceResponse>(endpoint);
  },

  /**
   * Pre-download metadata preview for bulk URLs or playlist expansion.
   */
  async previewBatch(raw_text: string): Promise<BatchPreviewResponse> {
    return request<BatchPreviewResponse>('/api/preview-batch', {
      method: 'POST',
      body: JSON.stringify({ raw_text }),
    });
  },

  /**
   * Quick single-URL metadata preview before downloading.
   */
  async previewUrl(url: string): Promise<PreviewItem> {
    return request<PreviewItem>('/api/preview', {
      method: 'POST',
      body: JSON.stringify({ url }),
    });
  },

  /**
   * Update runtime global bandwidth throttling limit in KB/s.
   */
  async updateBandwidthLimit(rate_limit_kbps: number | null): Promise<BandwidthLimitResponse> {
    return request<BandwidthLimitResponse>('/api/settings/bandwidth', {
      method: 'PATCH',
      body: JSON.stringify({ rate_limit_kbps }),
    });
  },

  /**
   * Query active global bandwidth throttling limit.
   */
  async getBandwidthLimit(): Promise<BandwidthLimitResponse> {
    return request<BandwidthLimitResponse>('/api/settings/bandwidth');
  },

  /**
   * Fetch active application settings (optionally mask sensitive credentials).
   */
  async getSettings(maskSensitive: boolean = false): Promise<AppSettings> {
    const res = await request<any>(`/api/settings?mask_sensitive=${maskSensitive}`);
    return (res?.settings || res) as AppSettings;
  },

  /**
   * Update application settings (encrypted at rest via Windows DPAPI).
   */
  async updateSettings(data: UpdateAppSettingsRequest): Promise<AppSettings> {
    const res = await request<any>('/api/settings', {
      method: 'PATCH',
      body: JSON.stringify(data),
    });
    return (res?.settings || res) as AppSettings;
  },

  /**
   * Reset application settings to factory defaults.
   */
  async resetSettings(): Promise<AppSettings> {
    const res = await request<any>('/api/settings/reset', {
      method: 'POST',
    });
    return (res?.settings || res) as AppSettings;
  },

  /**
   * Fetch configured post-queue power action.
   */
  async getPowerAction(): Promise<PowerActionResponse> {
    return request<PowerActionResponse>('/api/power/action');
  },

  /**
   * Update configured post-queue power action.
   */
  async setPowerAction(action: string): Promise<PowerActionResponse> {
    return request<PowerActionResponse>('/api/power/action', {
      method: 'POST',
      body: JSON.stringify({ action }),
    });
  },

  /**
   * Abort a pending Windows shutdown.
   */
  async abortShutdown(): Promise<{ aborted: boolean; status: string }> {
    return request<{ aborted: boolean; status: string }>('/api/power/abort', {
      method: 'POST',
    });
  },

  /**
   * Query GitHub releases for available yt-dlp updates.
   */
  async checkUpdate(force: boolean = false): Promise<UpdateCheckResult> {
    return request<UpdateCheckResult>(`/api/update/check?force=${force}`);
  },

  /**
   * Download and install the latest yt-dlp binary with SHA-256 supply chain verification.
   */
  async runUpdate(): Promise<UpdateRunResult> {
    return request<UpdateRunResult>('/api/update/run', {
      method: 'POST',
    });
  },

  /**
   * Check engine health, local yt-dlp version, and update status.
   */
  async getEngineStatus(force: boolean = false): Promise<EngineStatusResponse> {
    return request<EngineStatusResponse>(`/api/engine/status?force=${force}`);
  },

  /**
   * Trigger dynamic engine binary update.
   */
  async updateEngine(): Promise<UpdateRunResult> {
    return request<UpdateRunResult>('/api/engine/update', {
      method: 'POST',
    });
  },

  /**
   * Fetch download history.
   */
  async getHistory(search?: string, limit?: number, offset?: number): Promise<HistoryListResponse> {
    const params = new URLSearchParams();
    if (search) params.append('search', search);
    if (limit !== undefined) params.append('limit', limit.toString());
    if (offset !== undefined) params.append('offset', offset.toString());
    const query = params.toString() ? `?${params.toString()}` : '';
    return request<HistoryListResponse>(`/api/history${query}`);
  },

  /**
   * Check if a URL or video ID was previously downloaded.
   */
  async checkDuplicate(url: string): Promise<CheckDuplicateResponse> {
    return request<CheckDuplicateResponse>('/api/history/check-duplicate', {
      method: 'POST',
      body: JSON.stringify({ url }),
    });
  },

  /**
   * Delete a single record from download history.
   */
  async deleteHistory(id: number | string): Promise<{ success: boolean; deleted_id: number | string }> {
    return request<{ success: boolean; deleted_id: number | string }>(`/api/history/${id}`, {
      method: 'DELETE',
    });
  },

  /**
   * Clear all download history.
   */
  async clearHistory(): Promise<{ success: boolean; message: string }> {
    return request<{ success: boolean; message: string }>('/api/history', {
      method: 'DELETE',
    });
  },
};

