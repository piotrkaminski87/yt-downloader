import { useCallback, useEffect, useRef, useState } from 'react';
import { api, getAuthToken, getWebSocketUrl } from '../services/api';
import {
  DownloadMode,
  FolderOrganizationTemplate,
  GlobalProgress,
  TaskProgress,
  WebSocketProgressMessage,
} from '../types';

export function useDownloadManager() {
  const [tasks, setTasks] = useState<TaskProgress[]>([]);
  const [globalProgress, setGlobalProgress] = useState<GlobalProgress>({
    total_files: 0,
    completed_files: 0,
    failed_files: 0,
    active_files: 0,
    queued_files: 0,
    overall_progress_percent: 0.0,
    total_speed_bps: 0.0,
    overall_eta_seconds: null,
  });
  const [isConnected, setIsConnected] = useState<boolean>(false);
  const [connectionError, setConnectionError] = useState<string | null>(null);

  const socketRef = useRef<WebSocket | null>(null);
  const reconnectTimeoutRef = useRef<number | null>(null);
  const pingIntervalRef = useRef<number | null>(null);

  /**
   * Connect and maintain real-time WebSocket connection to /ws/progress.
   */
  const connectWebSocket = useCallback(() => {
    if (socketRef.current?.readyState === WebSocket.OPEN) {
      return;
    }

    const token = getAuthToken();
    if (!token) {
      setConnectionError('Authentication token missing. Please open with ?token=...');
      return;
    }

    const wsUrl = getWebSocketUrl();
    try {
      const ws = new WebSocket(wsUrl);
      socketRef.current = ws;

      ws.onopen = () => {
        setIsConnected(true);
        setConnectionError(null);

        // Keep-alive ping interval
        if (pingIntervalRef.current) clearInterval(pingIntervalRef.current);
        pingIntervalRef.current = window.setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: 'ping' }));
          }
        }, 15000);
      };

      ws.onmessage = (event) => {
        try {
          const data: WebSocketProgressMessage = JSON.parse(event.data);

          if (data.event === 'snapshot') {
            if (data.tasks) {
              setTasks(data.tasks);
            }
            if (data.global_progress) {
              setGlobalProgress(data.global_progress);
            }
          } else if (data.task) {
            const updatedTask = data.task;
            setTasks((prevTasks) => {
              const index = prevTasks.findIndex((t) => t.task_id === updatedTask.task_id);
              if (index >= 0) {
                const next = [...prevTasks];
                next[index] = updatedTask;
                return next;
              }
              return [updatedTask, ...prevTasks];
            });

            if (data.global_progress) {
              setGlobalProgress(data.global_progress);
            }
          }
        } catch (err) {
          console.debug('Received non-JSON or ping/pong frame:', err);
        }
      };

      ws.onclose = () => {
        setIsConnected(false);
        socketRef.current = null;
        if (pingIntervalRef.current) clearInterval(pingIntervalRef.current);

        // Exponential backoff reconnect
        if (reconnectTimeoutRef.current) clearTimeout(reconnectTimeoutRef.current);
        reconnectTimeoutRef.current = window.setTimeout(() => {
          connectWebSocket();
        }, 3000);
      };

      ws.onerror = (err) => {
        console.debug('WebSocket error encountered:', err);
        setConnectionError('WebSocket disconnected from desktop backend.');
      };
    } catch (err) {
      setConnectionError(`Failed establishing WebSocket: ${err}`);
    }
  }, []);

  useEffect(() => {
    connectWebSocket();

    // Fetch initial task state via REST fallback if token is present
    if (getAuthToken()) {
      api.fetchTasks().then((res) => {
        setTasks(res.tasks);
        if (res.global_progress) {
          setGlobalProgress(res.global_progress);
        }
      }).catch((err) => {
        console.warn('Initial REST task fetch failed (backend might still be starting):', err);
      });
    }

    return () => {
      if (reconnectTimeoutRef.current) clearTimeout(reconnectTimeoutRef.current);
      if (pingIntervalRef.current) clearInterval(pingIntervalRef.current);
      if (socketRef.current) {
        socketRef.current.close();
      }
    };
  }, [connectWebSocket]);

  /**
   * Enqueue a batch of YouTube URLs.
   */
  const enqueueBatch = async (
    rawText: string,
    mode: DownloadMode,
    quality?: string,
    outputDir?: string,
    options?: {
      embed_metadata?: boolean;
      normalize_audio?: boolean;
      remove_sponsors?: boolean;
      split_chapters?: boolean;
      embed_chapters?: boolean;
      start_time?: string | null;
      end_time?: string | null;
      folder_template?: FolderOrganizationTemplate;
      rate_limit_kbps?: number | null;
    }
  ) => {
    const res = await api.enqueueBatch({
      raw_text: rawText,
      mode,
      quality,
      output_dir: outputDir,
      embed_metadata: options?.embed_metadata,
      normalize_audio: options?.normalize_audio,
      remove_sponsors: options?.remove_sponsors,
      split_chapters: options?.split_chapters,
      embed_chapters: options?.embed_chapters,
      start_time: options?.start_time || undefined,
      end_time: options?.end_time || undefined,
      folder_template: options?.folder_template,
      rate_limit_kbps: options?.rate_limit_kbps,
    });

    // Optimistically merge newly enqueued tasks
    if (res.tasks && res.tasks.length > 0) {
      setTasks((prev) => {
        const existingIds = new Set(prev.map((t) => t.task_id));
        const newOnes = res.tasks.filter((t) => !existingIds.has(t.task_id));
        return [...newOnes, ...prev];
      });
    }

    if (res.global_progress) {
      setGlobalProgress(res.global_progress);
    }

    return res;
  };

  /**
   * Cancel an individual task.
   */
  const cancelTask = async (taskId: string) => {
    try {
      await api.cancelTask(taskId);
      setTasks((prev) =>
        prev.map((t) => (t.task_id === taskId ? { ...t, status: 'cancelled' } : t))
      );
    } catch (err) {
      console.error(`Failed to cancel task ${taskId}:`, err);
    }
  };

  /**
   * Cancel all currently active and queued tasks.
   */
  const cancelAll = async () => {
    const cancellable = tasks.filter((t) =>
      ['queued', 'downloading', 'compressing_mp3'].includes(t.status)
    );
    await Promise.all(cancellable.map((t) => cancelTask(t.task_id)));
  };

  /**
   * Retry a failed or cancelled task.
   */
  const retryTask = async (taskId: string) => {
    try {
      const retried = await api.retryTask(taskId);
      setTasks((prev) =>
        prev.map((t) => (t.task_id === taskId ? retried : t))
      );
    } catch (err) {
      console.error(`Failed to retry task ${taskId}:`, err);
    }
  };

  /**
   * Pause an active download task.
   */
  const pauseTask = async (taskId: string) => {
    try {
      const paused = await api.pauseTask(taskId);
      setTasks((prev) =>
        prev.map((t) => (t.task_id === taskId ? paused : t))
      );
    } catch (err) {
      console.error(`Failed to pause task ${taskId}:`, err);
    }
  };

  /**
   * Resume a paused download task.
   */
  const resumeTask = async (taskId: string) => {
    try {
      const resumed = await api.resumeTask(taskId);
      setTasks((prev) =>
        prev.map((t) => (t.task_id === taskId ? resumed : t))
      );
    } catch (err) {
      console.error(`Failed to resume task ${taskId}:`, err);
    }
  };

  /**
   * Remove a completed/failed card from the local view.
   */
  const removeTaskFromView = (taskId: string) => {
    setTasks((prev) => prev.filter((t) => t.task_id !== taskId));
  };

  return {
    tasks,
    globalProgress,
    isConnected,
    connectionError,
    enqueueBatch,
    cancelTask,
    cancelAll,
    retryTask,
    pauseTask,
    resumeTask,
    removeTaskFromView,
  };
}
