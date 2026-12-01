'use client';

import React, { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { ArrowLeft, Award, Flame, History } from 'lucide-react';
import { Navbar } from '@/components/Navbar';
import { Avatar } from '@/components/Avatar';
import { TierBadge } from '@/components/TierBadge';
import { KarmaDelta, timeAgo } from '@/components/KarmaDelta';
import { karmaApi } from '@/lib/api';
import type { Achievement, KarmaTransaction, PublicIdentity } from '@/lib/types';

export default function PublicUserProfilePage() {
  const params = useParams();
  const id = String(params?.id || '');
  const [profile, setProfile] = useState<PublicIdentity | null>(null);
  const [history, setHistory] = useState<KarmaTransaction[]>([]);
  const [achievements, setAchievements] = useState<Achievement[]>([]);
  const [tab, setTab] = useState<'timeline' | 'achievements'>('timeline');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    karmaApi
      .getPublicProfile(id)
      .then((res) => {
        setProfile(res.profile);
        setHistory(res.history || []);
        setAchievements(res.achievements || []);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [id]);

  return (
    <div className="min-h-screen bg-[#080c10] text-slate-200 flex flex-col">
      <Navbar />
      <main className="max-w-4xl w-full mx-auto px-4 sm:px-6 py-8 relative z-10 space-y-6">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-mono text-slate-400 hover:text-[#00d4ff]"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Back to Leaderboard
        </Link>

        {loading ? (
          <div className="py-12 text-center font-mono text-xs text-slate-400">
            LOADING PUBLIC DOSSIER...
          </div>
        ) : error || !profile ? (
          <div className="rounded-xl border border-[#ff3355]/40 bg-[#ff3355]/10 p-6 font-mono text-xs text-[#ff3355]">
            {error || 'Profile not found.'}
          </div>
        ) : (
          <>
            <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-center gap-4">
                <Avatar
                  name={profile.displayName}
                  avatarUrl={profile.avatarUrl}
                  isRegistered={profile.isRegistered}
                  size="lg"
                />
                <div>
                  <div className="flex items-center gap-2">
                    <h1 className="text-xl font-mono font-black text-white">
                      {profile.displayName}
                    </h1>
                    <TierBadge tier={profile.tier} />
                  </div>
                  <div className="flex items-center gap-4 mt-2 text-xs font-mono text-slate-400">
                    <span>Rank #{profile.rank || '—'}</span>
                    <span className="inline-flex items-center gap-1">
                      <Flame className="w-3.5 h-3.5 text-amber-400" /> {profile.streakDays}d streak
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Award className="w-3.5 h-3.5 text-[#00d4ff]" /> {profile.achievementCount} badges
                    </span>
                  </div>
                </div>
              </div>

              <div className="text-left sm:text-right">
                <div className="text-[10px] font-mono text-slate-500 uppercase">Total Karma</div>
                <div
                  className={`text-3xl font-mono font-black ${
                    profile.totalKarma >= 0 ? 'text-[#00ff88]' : 'text-[#ff3355]'
                  }`}
                >
                  {profile.totalKarma}
                </div>
              </div>
            </div>

            {/* Tabs */}
            <div className="flex gap-2 border-b border-[#1e2d3d]">
              <button
                onClick={() => setTab('timeline')}
                className={`inline-flex items-center gap-1.5 px-4 py-2.5 font-mono text-xs border-b-2 transition ${
                  tab === 'timeline'
                    ? 'border-[#00d4ff] text-[#00d4ff] font-bold'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <History className="w-3.5 h-3.5" /> Timeline ({history.length})
              </button>
              <button
                onClick={() => setTab('achievements')}
                className={`inline-flex items-center gap-1.5 px-4 py-2.5 font-mono text-xs border-b-2 transition ${
                  tab === 'achievements'
                    ? 'border-[#00d4ff] text-[#00d4ff] font-bold'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Award className="w-3.5 h-3.5" /> Achievements ({achievements.length})
              </button>
            </div>

            {tab === 'timeline' ? (
              <div className="space-y-3">
                {history.length === 0 ? (
                  <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-8 text-center font-mono text-xs text-slate-500">
                    No karma transactions recorded yet.
                  </div>
                ) : (
                  history.map((tx) => (
                    <div
                      key={tx.id}
                      className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-4 flex items-center justify-between gap-4"
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-bold text-slate-200">
                            {tx.actionTitle}
                          </span>
                          <span className="text-[10px] font-mono text-slate-500">
                            @{tx.nodeId} · {timeAgo(tx.timestamp)}
                          </span>
                        </div>
                        <p className="text-xs text-slate-400 mt-1">{tx.description}</p>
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
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {achievements.length === 0 ? (
                  <div className="col-span-full rounded-xl border border-[#1e2d3d] bg-[#111820] p-8 text-center font-mono text-xs text-slate-500">
                    No achievements unlocked yet.
                  </div>
                ) : (
                  achievements.map((ach) => (
                    <div
                      key={ach.id}
                      className="rounded-xl border border-[#00d4ff]/30 bg-[#111820] p-4 flex items-center gap-3"
                    >
                      <Award className="w-8 h-8 text-amber-400 shrink-0" />
                      <div>
                        <div className="font-mono text-sm font-bold text-white">{ach.title}</div>
                        <div className="text-xs text-slate-400">{ach.description}</div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
