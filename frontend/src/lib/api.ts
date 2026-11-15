/**
 * API client for interacting with Django REST Framework backend.
 */
import { DashboardStats, Alert, EdgeNode, Stream } from './types';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

async function fetchJson<T>(endpoint: string, options?: RequestInit): Promise<T> {
  const url = `${API_BASE}${endpoint}`;
  const res = await fetch(url, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  });

  if (!res.ok) {
    throw new Error(`API Error ${res.status}: ${res.statusText}`);
  }

  return res.json();
}

export const cctvApi = {
  // Stats
  getStats: (): Promise<DashboardStats> => fetchJson<DashboardStats>('/api/v1/stats/'),

  // Nodes
  getNodes: (): Promise<{ nodes: EdgeNode[] }> => fetchJson<{ nodes: EdgeNode[] }>('/api/v1/nodes/'),

  // Streams
  getStreams: (): Promise<Stream[]> => fetchJson<Stream[]>('/api/v1/streams/pool/'),
  addStream: (url: string): Promise<{ status: string; stream_pool: Record<string, string | null> }> =>
    fetchJson('/api/v1/streams/add/', {
      method: 'POST',
      body: JSON.stringify({ url }),
    }),
  removeStream: (url: string): Promise<{ status: string }> =>
    fetchJson('/api/v1/streams/remove/', {
      method: 'POST',
      body: JSON.stringify({ url }),
    }),
  assignStream: (url: string, nodeId: string): Promise<{ status: string }> =>
    fetchJson('/api/v1/streams/assign/', {
      method: 'POST',
      body: JSON.stringify({ url, node_id: nodeId }),
    }),

  // Alerts
  getAlerts: (): Promise<{ alerts: Alert[] }> => fetchJson<{ alerts: Alert[] }>('/api/v1/alerts/live/'),
  clearAlerts: (): Promise<{ status: string }> =>
    fetchJson('/api/v1/alerts/clear/', { method: 'POST' }),

  // Stream URL helper for MJPEG
  getMjpegUrl: (nodeId: string, streamId: number | string): string =>
    `${API_BASE}/api/v1/streams/${nodeId}/${streamId}/mjpeg/`,
};
