/**
 * TypeScript Interfaces for Distributed CCTV & Human Activity Recognition System.
 * Matches Django REST Framework Serializers and WebSocket Message Formats.
 */

export interface EdgeNode {
  id?: number;
  node_id: string;
  hostname: string;
  cpu_cores: number;
  physical_cores?: number;
  ram_gb: number;
  max_streams: number;
  platform: string;
  status: 'online' | 'offline';
  cpu_pct: number;
  ram_pct: number;
  stream_count: number;
  avg_fps: number;
  last_seen: string | number;
  registered_at?: string;
  updated_at?: string;
}

export interface Stream {
  id?: number;
  url: string;
  name?: string;
  assigned_node_id?: string | null;
  is_active?: boolean;
}

export interface StreamStats {
  fps: number;
  model_ms: number;
  e2e_ms: number;
  timestamp: number;
  node_id: string;
  stream_id: number;
  stream_name: string;
  stream_url?: string;
}

export interface Detection {
  label: string;
  action: 'standing' | 'walking' | 'running' | 'fighting' | 'sitting' | 'unknown' | string;
  conf: number;
  track_id: number;
  box: [number, number, number, number];
}

export interface Alert {
  category: 'node_health' | 'stream_health' | 'performance' | 'summary' | string;
  level: 'info' | 'warning' | 'critical';
  title: string;
  message: string;
  node_id?: string | null;
  stream_id?: number | null;
  suggestion?: string | null;
  time: string;
  timestamp: number;
}

export interface DashboardStats {
  nodes: EdgeNode[];
  stream_pool: Record<string, string | null>;
  stream_stats: Record<string, StreamStats>;
  latest_detections: Record<string, Detection[]>;
  alert_count: number;
  server_time: number;
}

export type WebSocketMessage =
  | { type: 'initial_state'; nodes: EdgeNode[]; stream_pool: Record<string, string | null>; stream_stats: Record<string, StreamStats>; alert_count: number; server_time: number }
  | { type: 'stats_update'; nodes: EdgeNode[]; stream_pool: Record<string, string | null>; stream_stats: Record<string, StreamStats>; latest_detections: Record<string, Detection[]>; server_time: number }
  | { type: 'new_alert'; alert: Alert }
  | { type: 'stats_broadcast'; data: DashboardStats }
  | { type: 'pong'; timestamp: number };
