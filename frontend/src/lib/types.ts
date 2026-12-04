/**
 * TypeScript Interfaces for SLAVERY Gamified Karma CCTV System.
 * Covers both Gamified Karma models and Edge Node / Stream monitoring.
 */

export type IdentityTier =
  | 'paragon'
  | 'guardian'
  | 'citizen'
  | 'delinquent'
  | 'troublemaker'
  | 'outlaw';

export interface PublicIdentity {
  id: string;
  rawId?: number;
  isRegistered: boolean;
  displayName: string;
  avatarUrl: string | null;
  totalKarma: number;
  rank: number;
  tier: IdentityTier;
  achievementCount: number;
  streakDays: number;
}

export interface UserProfile {
  id: number;
  username: string;
  email: string;
  gamertag: string;
  bio: string;
  avatar_url: string;
  face_enrolled: boolean;
  total_karma: number;
  karma_rank: number | null;
  level: IdentityTier;
  streak_days: number;
  last_active_date: string | null;
  is_superadmin: boolean;
  achievement_count: number;
}

export interface KarmaTransaction {
  id: string;
  timestamp: string;
  delta: number;
  balanceAfter: number;
  actionKey: string;
  actionTitle: string;
  description: string;
  snapshotSignedUrl: string | null;
  nodeId: string;
}

export interface LeaderboardEntry {
  rank: number;
  identity: PublicIdentity;
  totalKarma: number;
  weeklyDelta: number;
}

export interface PaginatedResult<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface ConductReviewEvent {
  id: number;
  event_id: string;
  node_id: string;
  stream_id: number;
  label: string;
  action: string;
  confidence: number;
  track_id: number;
  box: number[];
  timestamp: string;
  event_start: string | null;
  event_end: string | null;
  object_tracks: Record<string, unknown>[];
  temporal_model: string;
  policy_evaluation: Record<string, unknown>;
  agents: { agent: string; status: string }[];
  evidence_url: string | null;
  evidence_media_type: string | null;
  evidence_available: boolean;
  resolved_identity: string | null;
  review_status: 'pending' | 'approved' | 'rejected';
  reviewed_at: string | null;
  review_reason: string;
}

export interface ConductAppeal {
  id: number;
  detection: ConductReviewEvent;
  appellant_name: string;
  reason: string;
  status: 'pending' | 'upheld' | 'reversed';
  created_at: string;
}

export interface Place {
  id: number;
  name: string;
  slug: string;
  timezone: string;
  is_active: boolean;
  created_at: string;
}

export interface PlaceZone {
  id: number;
  place: number;
  name: string;
  node_id: string;
  stream_id: number;
  polygon: number[][];
  is_active: boolean;
}

export interface PlaceSchedule {
  id: number;
  place: number;
  name: string;
  weekdays: number[];
  starts_at: string;
  ends_at: string;
  grace_period_minutes: number;
  effective_from: string | null;
  effective_until: string | null;
  is_active: boolean;
}

export interface ConductPolicy {
  id: number;
  place: number;
  zone: number | null;
  action_key: string;
  label: string;
  point_delta: number;
  schedule: number | null;
  grace_period_minutes: number;
  cooldown_seconds: number;
  daily_cap: number;
  requires_human_review: boolean;
  is_active: boolean;
  effective_from: string | null;
  effective_until: string | null;
}

export interface ScoringRule {
  id: number;
  actionKey: string;
  label: string;
  pointDelta: number;
  descriptionTemplate: string;
  cooldownSeconds: number;
  dailyCap: number;
  isActive: boolean;
}

export interface Achievement {
  id: string;
  code: string;
  title: string;
  description: string;
  badgeIconUrl: string;
  unlockedAt: string | null;
}

export type AlertLevel = 'info' | 'warning' | 'critical';

export interface AlertItem {
  id: string;
  level: AlertLevel;
  category?: string;
  title: string;
  message: string;
  isBroadcast?: boolean;
  targetUser?: string | null;
  isRead: boolean;
  createdAt: string;
}

export interface AnonymousIdentityItem {
  id: number;
  alias: string;
  sample_face_url: string;
  total_karma: number;
  is_claimed: boolean;
  claim_status: 'unclaimed' | 'pending_review' | 'claimed';
  pending_claim_user: number | null;
  pending_claim_confidence: number | null;
  first_seen: string;
  last_seen: string;
  detection_count: number;
  expires_at: string;
  action_count: number;
}

export interface AuditEntry {
  id: number;
  admin: string;
  actionType: string;
  targetDescription: string;
  oldValue: Record<string, unknown> | null;
  newValue: Record<string, unknown> | null;
  reason: string;
  ipAddress: string | null;
  createdAt: string;
}

export interface AdminKarmaOverrideItem {
  id: number;
  adminGamertag: string;
  targetName: string;
  delta: number;
  reason: string;
  old_total: number;
  new_total: number;
  created_at: string;
}

export interface AdminDashboardStats {
  detections_today: number;
  new_users_today: number;
  karma_transactions_today: number;
  unclaimed_identities: number;
  pending_claims: number;
  hourly_karma: { hour: string; transactions: number }[];
  recent_detections: {
    id: number;
    nodeId: string;
    streamId: number;
    trackId: number;
    action: string;
    confidence: number;
    identity: string;
    timestamp: string;
  }[];
}

export interface KarmaTickerPayload {
  identity: PublicIdentity;
  delta: number;
  description: string;
  timestamp: string;
}

export interface NodeHealthPayload {
  nodeId: string;
  cpuPct: number;
  ramPct: number;
  avgFps: number;
  streamCount: number;
  status: 'online' | 'offline';
}

export type WSEventType =
  | 'LEADERBOARD_UPDATE'
  | 'KARMA_TICKER'
  | 'KARMA_AWARDED'
  | 'ACHIEVEMENT_UNLOCKED'
  | 'ALERT_RECEIVED'
  | 'NODE_HEALTH'
  | 'LIVE_DETECTION'
  | 'ANOMALY_FLAG'
  | 'ALERT_ECHO';

export interface WSMessage<T = unknown> {
  event: WSEventType;
  data: T;
}

// Existing Edge Node / Stream types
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
  is_active?: boolean;
  cpu_pct: number;
  ram_pct: number;
  stream_count: number;
  avg_fps: number;
  last_seen: string | number;
}

export interface StreamStats {
  fps: number;
  model_ms: number;
  e2e_ms: number;
  timestamp: number;
  node_id: string;
  stream_id: number;
  stream_name: string;
}

export interface Detection {
  label: string;
  action: string;
  conf: number;
  track_id: number;
  box: [number, number, number, number];
}

export interface Alert {
  category: string;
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

export type CctvWebSocketMessage =
  | { type: 'initial_state'; nodes: EdgeNode[]; stream_pool: Record<string, string | null>; stream_stats: Record<string, StreamStats>; alert_count: number; server_time: number }
  | { type: 'stats_update'; nodes: EdgeNode[]; stream_pool: Record<string, string | null>; stream_stats: Record<string, StreamStats>; latest_detections: Record<string, Detection[]>; server_time: number }
  | { type: 'new_alert'; alert: Alert }
  | { type: 'stats_broadcast'; data: DashboardStats }
  | { type: 'pong'; timestamp: number };
