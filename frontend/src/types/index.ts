export type TaskStatus =
  | 'queued'
  | 'downloading'
  | 'compressing_mp3'
  | 'paused'
  | 'completed'
  | 'error'
  | 'cancelled';

export type DownloadMode = 'video' | 'mp3';

export type VideoQuality = '720p' | '1080p' | 'best';

export type AudioBitrate = '128' | '192' | '320' | 'V0' | 'V2';

export type FolderOrganizationTemplate = 'flat' | 'by_uploader' | 'by_date';

export interface TaskProgress {
  task_id: string;
  url: string;
  mode: DownloadMode;
  video_quality: VideoQuality;
  audio_bitrate: AudioBitrate;
  status: TaskStatus;
  title?: string | null;
  thumbnail?: string | null;
  duration?: number | null;
  duration_seconds?: number | null;
  format_label?: string | null;
  progress_percent: number;
  downloaded_bytes: number;
  total_bytes?: number | null;
  speed_bps?: number | null;
  eta_seconds?: number | null;
  error_message?: string | null;
  output_path?: string | null;
  file_path?: string | null;
  filePath?: string | null;
  destinationPath?: string | null;
  target_dir?: string | null;
  split_chapters?: boolean;
  embed_chapters?: boolean;
  start_time?: string | null;
  end_time?: string | null;
  folder_template?: FolderOrganizationTemplate;
  rate_limit_kbps?: number | null;
  created_at: number;
  updated_at: number;
}

export interface GlobalProgress {
  total_files: number;
  completed_files: number;
  failed_files: number;
  active_files: number;
  queued_files: number;
  overall_progress_percent: number;
  total_speed_bps: number;
  overall_eta_seconds?: number | null;
}

export interface SanitizedUrlItem {
  url: string;
  video_id: string;
  already_downloaded: boolean;
}

export interface SanitizeUrlsResponse {
  valid_urls: string[];
  discarded_count: number;
  items?: SanitizedUrlItem[];
  already_downloaded_count?: number;
  already_downloaded_urls?: string[];
}

export interface BatchCreateTasksRequest {
  raw_text: string;
  mode: DownloadMode;
  quality?: string;
  output_dir?: string;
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

export interface BandwidthLimitResponse {
  rate_limit_kbps: number | null;
  status: string;
}

export interface DiskSpaceResponse {
  path: string;
  free_bytes: number;
  free_mb: number;
  total_mb: number;
  percent_free: number;
}

export interface PreviewItem {
  url: string;
  title: string;
  duration_seconds?: number | null;
  thumbnail?: string | null;
  channel?: string | null;
}

export interface BatchPreviewResponse {
  items: PreviewItem[];
  total_items: number;
  discarded_count: number;
}

export interface BatchCreateTasksResponse {
  enqueued_count: number;
  discarded_count: number;
  tasks: TaskProgress[];
  global_progress: GlobalProgress;
}

export interface TaskListResponse {
  tasks: TaskProgress[];
  global_progress?: GlobalProgress;
}

export interface WebSocketProgressMessage {
  event: 'task_update' | 'task_completed' | 'task_error' | 'task_cancelled' | 'snapshot';
  task?: TaskProgress;
  tasks?: TaskProgress[];
  global_progress?: GlobalProgress;
}

export interface AppSettings {
  proxy_url?: string | null;
  default_download_dir?: string | null;
  folder_template: FolderOrganizationTemplate;
  default_mode: DownloadMode;
  default_format?: string | null;
  default_audio_bitrate: AudioBitrate;
  default_video_quality: VideoQuality;
  embed_metadata: boolean;
  normalize_audio: boolean;
  remove_sponsors: boolean;
  split_chapters: boolean;
  rate_limit_kbps?: number | null;
  minimize_to_tray?: boolean;
  enable_clipboard_monitor?: boolean;
  max_concurrent_downloads?: number;
  post_queue_action?: string;
}

export type PowerActionType = 'none' | 'quit' | 'sleep' | 'shutdown';

export interface PowerActionResponse {
  action: PowerActionType | string;
  status: string;
}

export interface UpdateAppSettingsRequest {
  proxy_url?: string | null;
  default_download_dir?: string | null;
  folder_template?: FolderOrganizationTemplate;
  default_mode?: DownloadMode;
  default_format?: string | null;
  default_audio_bitrate?: AudioBitrate;
  default_video_quality?: VideoQuality;
  embed_metadata?: boolean;
  normalize_audio?: boolean;
  remove_sponsors?: boolean;
  split_chapters?: boolean;
  rate_limit_kbps?: number | null;
  minimize_to_tray?: boolean;
  enable_clipboard_monitor?: boolean;
  max_concurrent_downloads?: number;
  post_queue_action?: string;
}

export interface UpdateCheckResult {
  update_available: boolean;
  current_version: string;
  latest_version: string;
  release_name?: string | null;
  release_notes?: string | null;
  published_at?: string | null;
  binary_url?: string | null;
  checksums_url?: string | null;
}

export interface UpdateRunResult {
  success: boolean;
  current_version: string;
  latest_version: string;
  binary_path: string;
  sha256: string;
  message: string;
}

export interface EngineStatusResponse {
  current_version: string;
  latest_version?: string | null;
  status: 'up_to_date' | 'update_available' | string;
  release_name?: string | null;
  published_at?: string | null;
}

export interface HistoryRecord {
  id: number;
  video_id: string;
  url: string;
  title: string;
  format: string;
  quality: string;
  file_path: string;
  file_size: number;
  downloaded_at: string;
  file_exists: boolean;
}

export interface CheckDuplicateResponse {
  is_duplicate: boolean;
  existing: HistoryRecord | null;
}

export interface HistoryListResponse {
  records: HistoryRecord[];
  count: number;
}

