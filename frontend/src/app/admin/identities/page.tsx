'use client';

import React, { useEffect, useState } from 'react';
import { Ghost, Trash2, CheckCircle2 } from 'lucide-react';
import { adminApi } from '@/lib/api';
import type { AnonymousIdentityItem } from '@/lib/types';
import { timeAgo } from '@/components/KarmaDelta';

export default function UnclaimedIdentitiesPage() {
  const [items, setItems] = useState<AnonymousIdentityItem[]>([]);
  const [sort, setSort] = useState('-last_seen');

  const load = () => {
    adminApi.getUnclaimed(sort).then(setItems).catch(() => {});
  };

  useEffect(() => {
    load();
  }, [sort]);

  const daysUntilExpiry = (expiresAt: string) => {
    const diff = Math.ceil((new Date(expiresAt).getTime() - Date.now()) / 86400000);
    return Math.max(0, diff);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-mono font-black text-white">UNCLAIMED IDENTITIES POOL</h1>
          <p className="text-xs text-slate-400">
            Anonymous individuals tracked by cameras prior to mobile sign-up (60-day privacy TTL).
          </p>
        </div>

        <select
          value={sort}
          onChange={(e) => setSort(e.target.value)}
          className="bg-[#0d1117] border border-[#1e2d3d] rounded-lg px-3 py-2 font-mono text-xs text-slate-200"
        >
          <option value="-last_seen">Sort: Recently Seen</option>
          <option value="-total_karma">Sort: Highest Karma</option>
          <option value="total_karma">Sort: Lowest Karma</option>
          <option value="expires_at">Sort: Expiring Soonest</option>
        </select>
      </div>

      {items.length === 0 ? (
        <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-10 text-center font-mono text-xs text-slate-500">
          No unclaimed anonymous identities in pool.
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {items.map((anon) => (
            <div
              key={anon.id}
              className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-4 flex flex-col justify-between gap-4"
            >
              <div className="flex items-start gap-3">
                {anon.sample_face_url ? (
                  <img
                    src={anon.sample_face_url}
                    alt={anon.alias}
                    className="w-12 h-12 rounded-full object-cover border border-[#1e2d3d]"
                  />
                ) : (
                  <div className="w-12 h-12 rounded-full border border-dashed border-slate-600 bg-[#0d1117] flex items-center justify-center text-slate-400 shrink-0">
                    <Ghost className="w-5 h-5" />
                  </div>
                )}

                <div className="min-w-0 flex-1">
                  <div className="font-mono text-sm font-bold text-white truncate">
                    {anon.alias}
                  </div>
                  <div className="text-[11px] font-mono text-slate-400">
                    Detections: {anon.detection_count} · Actions: {anon.action_count}
                  </div>
                  <div className="text-[10px] font-mono text-slate-500">
                    Last seen {timeAgo(anon.last_seen)} · TTL {daysUntilExpiry(anon.expires_at)}d left
                  </div>
                </div>

                <div
                  className={`font-mono text-lg font-black ${
                    anon.total_karma >= 0 ? 'text-[#00ff88]' : 'text-[#ff3355]'
                  }`}
                >
                  {anon.total_karma}
                </div>
              </div>

              {anon.claim_status === 'pending_review' && (
                <div className="rounded border border-amber-400/40 bg-amber-500/10 p-2.5 text-[11px] font-mono text-amber-300 space-y-2">
                  <div>
                    Pending Claim Review (Confidence:{' '}
                    {Math.round((anon.pending_claim_confidence || 0) * 100)}%)
                  </div>
                  <button
                    onClick={async () => {
                      await adminApi.approveClaim(anon.id);
                      load();
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#00ff88] text-[#080c10] font-bold"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" /> APPROVE MERGE
                  </button>
                </div>
              )}

              <div className="pt-2 border-t border-[#1e2d3d] flex justify-end">
                <button
                  onClick={async () => {
                    if (!confirm(`Permanently purge ${anon.alias}?`)) return;
                    await adminApi.deleteUnclaimed(anon.id);
                    load();
                  }}
                  className="inline-flex items-center gap-1 text-xs font-mono text-[#ff3355] hover:underline"
                >
                  <Trash2 className="w-3.5 h-3.5" /> Force Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
