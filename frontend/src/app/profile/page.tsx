'use client';

import React, { useEffect, useState, useCallback } from 'react';
import { useRouter } from 'next/navigation';
import { Award, Bell, Camera, CheckCircle2, Flame, History, Sparkles } from 'lucide-react';
import { Navbar } from '@/components/Navbar';
import { Avatar } from '@/components/Avatar';
import { TierBadge } from '@/components/TierBadge';
import { KarmaDelta, timeAgo } from '@/components/KarmaDelta';
import { useAuth } from '@/lib/auth-context';
import { useUserFeedWS } from '@/lib/websocket';
import { API_BASE, karmaApi } from '@/lib/api';
import type { Achievement, AlertItem, KarmaTransaction, WSMessage } from '@/lib/types';

export default function MyProfilePage() {
  const router = useRouter();
  const { user, loading, isLoggedIn, refreshUser } = useAuth();
  const [tab, setTab] = useState<'timeline' | 'achievements' | 'alerts' | 'biometrics'>('timeline');
  const [history, setHistory] = useState<KarmaTransaction[]>([]);
  const [achievements, setAchievements] = useState<Achievement[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [claimPreview, setClaimPreview] = useState<{
    match_found: boolean;
    anonymous_identity_id?: number;
    anonymous_alias?: string;
    confidence?: number;
    requires_manual_review?: boolean;
    unclaimed_stats?: { total_actions: number; accumulated_points: number };
  } | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!loading && !isLoggedIn) {
      router.replace('/login');
    }
  }, [loading, isLoggedIn, router]);

  const loadData = useCallback(async () => {
    if (!isLoggedIn) return;
    try {
      const [h, a, al] = await Promise.all([
        karmaApi.getMyHistory(),
        karmaApi.getAchievements(),
        karmaApi.getMyAlerts(),
      ]);
      setHistory(h.results || []);
      setAchievements(a || []);
      setAlerts(al || []);
    } catch {
      // ignore
    }
  }, [isLoggedIn]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleUserWs = useCallback(
    (msg: WSMessage) => {
      if (msg.event === 'KARMA_AWARDED') {
        const tx = msg.data as KarmaTransaction;
        setHistory((prev) => [tx, ...prev]);
        refreshUser();
      } else if (msg.event === 'ALERT_RECEIVED') {
        const al = msg.data as AlertItem;
        setAlerts((prev) => [al, ...prev]);
      } else if (msg.event === 'ACHIEVEMENT_UNLOCKED') {
        loadData();
      }
    },
    [refreshUser, loadData]
  );

  const { isConnected } = useUserFeedWS(isLoggedIn, handleUserWs);

  const handleSelfieUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        setStatusMsg('Enrolling biometric face vector...');
        await karmaApi.enrollFace(String(reader.result));
        await refreshUser();
        const preview = await karmaApi.previewClaim();
        setClaimPreview(preview);
        setStatusMsg('Face enrolled! Embedding stored securely (no raw photo saved).');
      } catch (err) {
        setStatusMsg(err instanceof Error ? err.message : 'Enrollment failed');
      }
    };
    reader.readAsDataURL(file);
  };

  const handleClaimConfirm = async () => {
    if (!claimPreview?.anonymous_identity_id) return;
    try {
      const res = await karmaApi.confirmClaim(claimPreview.anonymous_identity_id);
      setStatusMsg(
        res.pending_review
          ? 'Borderline match flagged for SuperAdmin review.'
          : `Claimed ${res.points_transferred ?? 0} karma points!`
      );
      await refreshUser();
      await loadData();
      setClaimPreview(null);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : 'Claim failed');
    }
  };

  if (loading || !user) {
    return (
      <div className="min-h-screen bg-[#080c10] flex items-center justify-center font-mono text-xs text-slate-400">
        LOADING PROFILE...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#080c10] text-slate-200 flex flex-col">
      <Navbar />
      <main className="max-w-5xl w-full mx-auto px-4 sm:px-6 py-8 relative z-10 space-y-6">
        {/* Header Card */}
        <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <Avatar name={user.gamertag} avatarUrl={user.avatar_url || null} size="lg" />
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-mono font-black text-white">{user.gamertag}</h1>
                <TierBadge tier={user.level} />
                <span
                  className={`text-[10px] font-mono px-2 py-0.5 rounded border ${
                    isConnected
                      ? 'text-[#00ff88] border-[#00ff88]/40 bg-[#00ff88]/10'
                      : 'text-amber-400 border-amber-400/40'
                  }`}
                >
                  {isConnected ? 'LIVE FEED' : 'OFFLINE'}
                </span>
              </div>
              <div className="flex items-center gap-4 mt-2 text-xs font-mono text-slate-400">
                <span>Rank #{user.karma_rank || '—'}</span>
                <span className="inline-flex items-center gap-1">
                  <Flame className="w-3.5 h-3.5 text-amber-400" /> {user.streak_days}d streak
                </span>
                <span>{user.face_enrolled ? 'Face Enrolled' : 'Face Not Enrolled'}</span>
              </div>
            </div>
          </div>

          <div className="text-left sm:text-right">
            <div className="text-[10px] font-mono text-slate-500 uppercase">My Karma</div>
            <div
              className={`text-3xl font-mono font-black ${
                user.total_karma >= 0 ? 'text-[#00ff88]' : 'text-[#ff3355]'
              }`}
            >
              {user.total_karma}
            </div>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-[#1e2d3d]">
          {[
            { id: 'timeline', label: 'Karma Timeline', icon: History },
            { id: 'achievements', label: 'Achievements', icon: Award },
            { id: 'alerts', label: `Alert Inbox (${alerts.filter((a) => !a.isRead).length})`, icon: Bell },
            { id: 'biometrics', label: 'Face Enroll & Claim', icon: Camera },
          ].map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setTab(id as typeof tab)}
              className={`inline-flex items-center gap-1.5 px-4 py-2.5 font-mono text-xs border-b-2 transition ${
                tab === id
                  ? 'border-[#00d4ff] text-[#00d4ff] font-bold'
                  : 'border-transparent text-slate-400 hover:text-slate-200'
              }`}
            >
              <Icon className="w-3.5 h-3.5" /> {label}
            </button>
          ))}
        </div>

        {tab === 'timeline' && (
          <div className="space-y-3">
            {history.length === 0 ? (
              <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-8 text-center font-mono text-xs text-slate-500">
                No karma events yet. Walk past an active camera to earn points.
              </div>
            ) : (
              history.map((tx) => (
                <div
                  key={tx.id}
                  className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-4 flex items-center justify-between gap-4"
                >
                  <div className="flex items-center gap-3">
                    {tx.snapshotSignedUrl && (
                      <a
                        href={`${API_BASE}${tx.snapshotSignedUrl}`}
                        target="_blank"
                        rel="noreferrer"
                        className="shrink-0"
                      >
                        <img
                          src={`${API_BASE}${tx.snapshotSignedUrl}`}
                          alt="Evidence"
                          className="w-12 h-12 rounded object-cover border border-[#1e2d3d]"
                        />
                      </a>
                    )}
                    <div>
                      <div className="font-mono text-xs font-bold text-slate-100">
                        {tx.actionTitle}{' '}
                        <span className="text-slate-500 font-normal">
                          · @{tx.nodeId} · {timeAgo(tx.timestamp)}
                        </span>
                      </div>
                      <p className="text-xs text-slate-400 mt-1">{tx.description}</p>
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <KarmaDelta delta={tx.delta} />
                    <div className="text-[10px] font-mono text-slate-500 mt-1">
                      Bal: {tx.balanceAfter}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {tab === 'achievements' && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {achievements.map((ach) => {
              const unlocked = !!ach.unlockedAt;
              return (
                <div
                  key={ach.id}
                  className={`rounded-xl border p-4 flex items-center gap-3 ${
                    unlocked
                      ? 'border-[#00ff88]/40 bg-[#111820]'
                      : 'border-[#1e2d3d] bg-[#0d1117]/60 opacity-60'
                  }`}
                >
                  <Award
                    className={`w-8 h-8 shrink-0 ${unlocked ? 'text-amber-400' : 'text-slate-600'}`}
                  />
                  <div>
                    <div className="font-mono text-sm font-bold text-white">{ach.title}</div>
                    <div className="text-xs text-slate-400">{ach.description}</div>
                    <div className="text-[10px] font-mono text-slate-500 mt-1">
                      {unlocked ? `Unlocked ${timeAgo(ach.unlockedAt!)}` : 'Locked'}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {tab === 'alerts' && (
          <div className="space-y-3">
            {alerts.length === 0 ? (
              <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-8 text-center font-mono text-xs text-slate-500">
                Alert inbox is empty.
              </div>
            ) : (
              alerts.map((al) => (
                <div
                  key={al.id}
                  className={`rounded-xl border p-4 flex items-start justify-between gap-4 ${
                    al.isRead
                      ? 'border-[#1e2d3d] bg-[#0d1117]/70'
                      : 'border-[#00d4ff]/50 bg-[#111820]'
                  }`}
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`text-[10px] font-mono uppercase px-1.5 py-0.5 rounded ${
                          al.level === 'critical'
                            ? 'bg-[#ff3355]/20 text-[#ff3355]'
                            : al.level === 'warning'
                              ? 'bg-amber-500/20 text-amber-300'
                              : 'bg-[#00d4ff]/20 text-[#00d4ff]'
                        }`}
                      >
                        {al.level}
                      </span>
                      <span className="font-mono text-xs font-bold text-white">{al.title}</span>
                    </div>
                    <p className="text-xs text-slate-300 mt-1.5">{al.message}</p>
                  </div>
                  {!al.isRead && (
                    <button
                      onClick={async () => {
                        await karmaApi.markAlertRead(al.id);
                        setAlerts((prev) =>
                          prev.map((x) => (x.id === al.id ? { ...x, isRead: true } : x))
                        );
                      }}
                      className="inline-flex items-center gap-1 text-[10px] font-mono text-[#00d4ff] hover:underline shrink-0"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Mark Read
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {tab === 'biometrics' && (
          <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-6 space-y-5">
            <div>
              <h2 className="font-mono text-sm font-bold text-white">
                BIOMETRIC FACE ENROLLMENT & HISTORY CLAIM
              </h2>
              <p className="text-xs text-slate-400 mt-1">
                Upload a clear selfie to compute your 512-d ArcFace embedding and recover any pre-registration Inconnu points. Raw images are never stored.
              </p>
            </div>

            {statusMsg && (
              <div className="rounded-lg border border-[#00d4ff]/40 bg-[#00d4ff]/10 px-3 py-2 text-xs font-mono text-[#00d4ff]">
                {statusMsg}
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3">
              <label className="cursor-pointer inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#00d4ff] text-[#080c10] font-mono text-xs font-bold hover:bg-[#33ddff] transition">
                <Camera className="w-4 h-4" />
                <span>Enroll Selfie Photo</span>
                <input type="file" accept="image/*" onChange={handleSelfieUpload} className="hidden" />
              </label>

              {user.face_enrolled && (
                <button
                  onClick={async () => {
                    const p = await karmaApi.previewClaim();
                    setClaimPreview(p);
                  }}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-[#00ff88]/50 text-[#00ff88] font-mono text-xs font-bold hover:bg-[#00ff88]/10 transition"
                >
                  <Sparkles className="w-4 h-4" /> Scan Anonymous Pool
                </button>
              )}
            </div>

            {claimPreview && (
              <div className="rounded-xl border border-[#1e2d3d] bg-[#0d1117] p-4 space-y-3">
                {claimPreview.match_found ? (
                  <>
                    <div className="font-mono text-xs text-[#00ff88] font-bold">
                      MATCH FOUND: {claimPreview.anonymous_alias} (
                      {Math.round((claimPreview.confidence || 0) * 100)}% similarity)
                    </div>
                    <div className="text-xs text-slate-300 font-mono">
                      Actions: {claimPreview.unclaimed_stats?.total_actions ?? 0} | Accumulated
                      Points: {claimPreview.unclaimed_stats?.accumulated_points ?? 0}
                    </div>
                    <button
                      onClick={handleClaimConfirm}
                      className="px-4 py-2 rounded-lg bg-[#00ff88] text-[#080c10] font-mono text-xs font-black"
                    >
                      {claimPreview.requires_manual_review
                        ? 'SUBMIT FOR ADMIN REVIEW'
                        : 'CLAIM MY HISTORY'}
                    </button>
                  </>
                ) : (
                  <div className="font-mono text-xs text-slate-400">
                    No matching unclaimed anonymous profile found.
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
