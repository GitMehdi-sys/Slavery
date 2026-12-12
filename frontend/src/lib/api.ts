/**
 * Typed REST API client with JWT token injection and automatic 401 refresh retry.
 */
import type {
  Achievement,
  AdminDashboardStats,
  AdminKarmaOverrideItem,
  Alert,
  AlertItem,
  AnonymousIdentityItem,
  AuditEntry,
  DashboardStats,
  ConductAppeal,
  ConductReviewEvent,
  ConductPolicy,
  EdgeNode,
  KarmaTransaction,
  LeaderboardEntry,
  PaginatedResult,
  Place,
  PlaceSchedule,
  PlaceZone,
  PublicIdentity,
  ScoringRule,
  UserProfile,
} from './types';

export const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

const ACCESS_KEY = 'slavery_access_token';
const REFRESH_KEY = 'slavery_refresh_token';

export const tokenStorage = {
  getAccess: (): string | null =>
    typeof window !== 'undefined' ? localStorage.getItem(ACCESS_KEY) : null,
  getRefresh: (): string | null =>
    typeof window !== 'undefined' ? localStorage.getItem(REFRESH_KEY) : null,
  setTokens: (access: string, refresh: string) => {
    if (typeof window !== 'undefined') {
      localStorage.setItem(ACCESS_KEY, access);
      localStorage.setItem(REFRESH_KEY, refresh);
    }
  },
  clear: () => {
    if (typeof window !== 'undefined') {
      localStorage.removeItem(ACCESS_KEY);
      localStorage.removeItem(REFRESH_KEY);
    }
  },
};

let refreshPromise: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  const refresh = tokenStorage.getRefresh();
  if (!refresh) return null;
  if (refreshPromise) return refreshPromise;

  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/token/refresh/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh }),
      });
      if (!res.ok) {
        tokenStorage.clear();
        return null;
      }
      const data = await res.json();
      if (data.access) {
        tokenStorage.setTokens(data.access, data.refresh || refresh);
        return data.access as string;
      }
      return null;
    } catch {
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

async function requestJson<T>(
  endpoint: string,
  options: RequestInit & { skipAuth?: boolean } = {},
  retried = false
): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string> | undefined),
  };

  if (!options.skipAuth) {
    const token = tokenStorage.getAccess();
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }
  }

  const res = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    headers,
  });

  if (res.status === 401 && !retried && !options.skipAuth) {
    const newAccess = await refreshAccessToken();
    if (newAccess) {
      return requestJson<T>(endpoint, options, true);
    }
  }

  if (res.status === 204) {
    return undefined as T;
  }

  const text = await res.text();
  const payload = text ? JSON.parse(text) : {};

  if (!res.ok) {
    const msg = payload?.detail || payload?.error || `HTTP ${res.status}: ${res.statusText}`;
    throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
  }

  return payload as T;
}

export const authApi = {
  login: async (email: string, password: string, totpCode = '') => {
    const data = await requestJson<{ access: string; refresh: string; user: UserProfile }>(
      '/api/v1/auth/login/',
      {
        method: 'POST',
        body: JSON.stringify({ email, password, totp_code: totpCode }),
        skipAuth: true,
      }
    );
    tokenStorage.setTokens(data.access, data.refresh);
    return data.user;
  },

  register: async (email: string, password: string, gamertag: string) => {
    const data = await requestJson<{ access: string; refresh: string; user: UserProfile }>(
      '/api/v1/auth/register/',
      {
        method: 'POST',
        body: JSON.stringify({ email, password, gamertag }),
        skipAuth: true,
      }
    );
    tokenStorage.setTokens(data.access, data.refresh);
    return data.user;
  },

  logout: async () => {
    const refresh = tokenStorage.getRefresh();
    if (refresh) {
      try {
        await requestJson('/api/v1/auth/logout/', {
          method: 'POST',
          body: JSON.stringify({ refresh }),
        });
      } catch {
        // Ignore network/token errors on logout
      }
    }
    tokenStorage.clear();
  },

  me: () => requestJson<UserProfile>('/api/v1/auth/me/'),
  updateMe: (patch: Partial<Pick<UserProfile, 'gamertag' | 'bio' | 'avatar_url'>>) =>
    requestJson<UserProfile>('/api/v1/auth/me/', {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
};

export const karmaApi = {
  getLeaderboard: (period: 'all' | 'week' | 'month' = 'all', type: 'top' | 'bottom' = 'top') =>
    requestJson<PaginatedResult<LeaderboardEntry>>(
      `/api/v1/karma/leaderboard/?period=${period}&type=${type}`,
      { skipAuth: true }
    ),

  getPublicRules: () =>
    requestJson<ScoringRule[]>('/api/v1/karma/rules/', { skipAuth: true }),

  getPublicProfile: (id: string) =>
    requestJson<{
      profile: PublicIdentity;
      history: KarmaTransaction[];
      achievements: Achievement[];
    }>(`/api/v1/karma/profile/${encodeURIComponent(id)}/`, { skipAuth: true }),

  getMyHistory: (page = 1, deltaType?: string) => {
    const q = new URLSearchParams({ page: String(page) });
    if (deltaType) q.set('delta_type', deltaType);
    return requestJson<PaginatedResult<KarmaTransaction>>(`/api/v1/karma/my-history/?${q.toString()}`);
  },

  getMyStats: () =>
    requestJson<{
      total_karma: number;
      rank: number | null;
      level: string;
      streak_days: number;
      achievements_count: number;
      face_enrolled: boolean;
    }>('/api/v1/karma/my-stats/'),

  getAchievements: () => requestJson<Achievement[]>('/api/v1/achievements/'),

  getMyAlerts: () => requestJson<AlertItem[]>('/api/v1/alerts/mine/'),
  markAlertRead: (id: string) =>
    requestJson<{ status: string }>(`/api/v1/alerts/${id}/read/`, { method: 'POST' }),

  enrollFace: (selfieBase64: string) =>
    requestJson<{ status: string; face_enrolled: boolean; embedding_dim: number }>(
      '/api/v1/identity/enroll-face/',
      { method: 'POST', body: JSON.stringify({ selfie_base64: selfieBase64 }) }
    ),

  previewClaim: () =>
    requestJson<{
      match_found: boolean;
      anonymous_identity_id?: number;
      anonymous_alias?: string;
      confidence?: number;
      requires_manual_review?: boolean;
      unclaimed_stats?: {
        total_actions: number;
        accumulated_points: number;
        first_seen: string;
        last_seen: string;
      };
    }>('/api/v1/identity/claim/preview/'),

  confirmClaim: (anonymousIdentityId: number) =>
    requestJson<{
      claimed: boolean;
      pending_review: boolean;
      points_transferred?: number;
      message?: string;
    }>('/api/v1/identity/claim/confirm/', {
      method: 'POST',
      body: JSON.stringify({ anonymous_identity_id: anonymousIdentityId }),
    }),
};

export const adminApi = {
  getStats: () => requestJson<AdminDashboardStats>('/api/v1/admin/stats/'),

  getRules: () => requestJson<ScoringRule[]>('/api/v1/admin/rules/'),
  createRule: (payload: Omit<ScoringRule, 'id'>) =>
    requestJson<ScoringRule>('/api/v1/admin/rules/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateRule: (id: number, payload: Partial<ScoringRule>) =>
    requestJson<ScoringRule>(`/api/v1/admin/rules/${id}/`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteRule: (id: number) =>
    requestJson<void>(`/api/v1/admin/rules/${id}/`, { method: 'DELETE' }),

  getUsers: (q = '') =>
    requestJson<UserProfile[]>(`/api/v1/admin/users/${q ? `?q=${encodeURIComponent(q)}` : ''}`),

  getOverrides: () => requestJson<AdminKarmaOverrideItem[]>('/api/v1/admin/karma/override/'),
  overrideKarma: (payload: {
    target_type: 'user' | 'anonymous';
    target_id: number;
    delta: number;
    reason: string;
  }) =>
    requestJson('/api/v1/admin/karma/override/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getUnclaimed: (sort = '-last_seen') =>
    requestJson<AnonymousIdentityItem[]>(`/api/v1/admin/identities/unclaimed/?sort=${sort}`),
  deleteUnclaimed: (id: number) =>
    requestJson<void>(`/api/v1/admin/identities/${id}/`, { method: 'DELETE' }),
  approveClaim: (id: number) =>
    requestJson(`/api/v1/admin/identities/${id}/approve-claim/`, { method: 'POST' }),

  getSentAlerts: () => requestJson<AlertItem[]>('/api/v1/admin/alerts/send/'),
  sendAlert: (payload: {
    target_type: 'all' | 'specific' | 'low_karma';
    target_user_id?: number;
    level: 'info' | 'warning' | 'critical';
    title: string;
    message: string;
    send_push: boolean;
  }) =>
    requestJson('/api/v1/admin/alerts/send/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getAuditLogs: (page = 1, actionType = '', search = '') => {
    const q = new URLSearchParams({ page: String(page) });
    if (actionType) q.set('type', actionType);
    if (search) q.set('search', search);
    return requestJson<PaginatedResult<AuditEntry>>(`/api/v1/admin/audit-logs/?${q.toString()}`);
  },

  getAdminNodes: () => requestJson<EdgeNode[]>('/api/v1/admin/nodes/'),
  toggleNode: (nodeId: string, isActive: boolean) =>
    requestJson<EdgeNode>('/api/v1/admin/nodes/', {
      method: 'PATCH',
      body: JSON.stringify({ node_id: nodeId, is_active: isActive }),
    }),
};

export interface UploadDetectionFrame {
  timestamp_ms: number;
  detections: { label: string; confidence: number; box: [number, number, number, number] }[];
}

export interface UploadDetectionResult {
  media_type: 'image' | 'video';
  width: number;
  height: number;
  duration_ms?: number;
  frames: UploadDetectionFrame[];
  message: string;
}

export const detectionTestApi = {
  analyzeUpload: async (file: File): Promise<UploadDetectionResult> => {
    const form = new FormData();
    form.append('media', file);
    const token = tokenStorage.getAccess();
    const response = await fetch(`${API_BASE}/api/v1/detections/test-upload/`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const message = payload?.detail || `HTTP ${response.status}: ${response.statusText}`;
      throw new Error(typeof message === 'string' ? message : JSON.stringify(message));
    }
    return payload as UploadDetectionResult;
  },
};

export const cctvApi = {
  getStats: (): Promise<DashboardStats> =>
    requestJson<DashboardStats>('/api/v1/stats/'),
  getNodes: (): Promise<{ nodes: EdgeNode[] }> =>
    requestJson<{ nodes: EdgeNode[] }>('/api/v1/nodes/'),
  addStream: (url: string): Promise<{ status: string; stream_pool: Record<string, string | null> }> =>
    requestJson('/api/v1/streams/add/', {
      method: 'POST',
      body: JSON.stringify({ url }),
    }),
  removeStream: (url: string): Promise<{ status: string }> =>
    requestJson('/api/v1/streams/remove/', {
      method: 'POST',
      body: JSON.stringify({ url }),
    }),
  assignStream: (url: string, nodeId: string): Promise<{ status: string }> =>
    requestJson('/api/v1/streams/assign/', {
      method: 'POST',
      body: JSON.stringify({ url, node_id: nodeId }),
    }),
  getAlerts: (): Promise<{ alerts: Alert[] }> =>
    requestJson<{ alerts: Alert[] }>('/api/v1/alerts/live/'),
  clearAlerts: (): Promise<{ status: string }> =>
    requestJson('/api/v1/alerts/clear/', { method: 'POST' }),
  getFeedToken: (nodeId: string, streamId: number | string): Promise<{ token: string }> =>
    requestJson(`/api/v1/streams/${encodeURIComponent(nodeId)}/${streamId}/feed-token/`, { method: 'POST' }),
  getMjpegUrl: (nodeId: string, streamId: number | string): string =>
    `${API_BASE}/api/v1/streams/${nodeId}/${streamId}/mjpeg/`,
};

export const reviewApi = {
  getPendingEvents: (page = 1) =>
    requestJson<PaginatedResult<ConductReviewEvent>>(`/api/v1/detections/review-queue/?page=${page}`),
  decideEvent: (id: number, decision: 'approved' | 'rejected', reason: string) =>
    requestJson<{ status: string; detection_id: number; karma_delta: number }>(`/api/v1/detections/${id}/review/`, {
      method: 'POST', body: JSON.stringify({ decision, reason }),
    }),
  getPendingAppeals: (page = 1) =>
    requestJson<PaginatedResult<ConductAppeal>>(`/api/v1/detections/appeals/review-queue/?page=${page}`),
  resolveAppeal: (id: number, decision: 'upheld' | 'reversed', resolution: string) =>
    requestJson<ConductAppeal>(`/api/v1/detections/appeals/${id}/resolve/`, {
      method: 'POST', body: JSON.stringify({ decision, resolution }),
    }),
};

export const policyApi = {
  listPlaces: () => requestJson<PaginatedResult<Place>>('/api/v1/policies/places/'),
  createPlace: (payload: Pick<Place, 'name' | 'slug' | 'timezone' | 'is_active'>) =>
    requestJson<Place>('/api/v1/policies/places/', { method: 'POST', body: JSON.stringify(payload) }),
  listZones: () => requestJson<PaginatedResult<PlaceZone>>('/api/v1/policies/zones/'),
  createZone: (payload: Omit<PlaceZone, 'id'>) =>
    requestJson<PlaceZone>('/api/v1/policies/zones/', { method: 'POST', body: JSON.stringify(payload) }),
  listSchedules: () => requestJson<PaginatedResult<PlaceSchedule>>('/api/v1/policies/schedules/'),
  createSchedule: (payload: Omit<PlaceSchedule, 'id'>) =>
    requestJson<PlaceSchedule>('/api/v1/policies/schedules/', { method: 'POST', body: JSON.stringify(payload) }),
  listConduct: () => requestJson<PaginatedResult<ConductPolicy>>('/api/v1/policies/conduct/'),
  createConduct: (payload: Omit<ConductPolicy, 'id'>) =>
    requestJson<ConductPolicy>('/api/v1/policies/conduct/', { method: 'POST', body: JSON.stringify(payload) }),
};
