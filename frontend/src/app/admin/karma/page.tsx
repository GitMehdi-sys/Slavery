'use client';

import React, { useEffect, useState } from 'react';
import { Zap } from 'lucide-react';
import { adminApi } from '@/lib/api';
import { KarmaDelta, timeAgo } from '@/components/KarmaDelta';
import type { AdminKarmaOverrideItem, AnonymousIdentityItem, UserProfile } from '@/lib/types';

export default function KarmaOverridesPage() {
  const [targetType, setTargetType] = useState<'user' | 'anonymous'>('user');
  const [users, setUsers] = useState<UserProfile[]>([]);
  const [anons, setAnons] = useState<AnonymousIdentityItem[]>([]);
  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState<number | ''>('');
  const [delta, setDelta] = useState<number>(10);
  const [reason, setReason] = useState('');
  const [overrides, setOverrides] = useState<AdminKarmaOverrideItem[]>([]);
  const [msg, setMsg] = useState<string | null>(null);

  const loadAll = async () => {
    try {
      const [u, a, ov] = await Promise.all([
        adminApi.getUsers(search),
        adminApi.getUnclaimed(),
        adminApi.getOverrides(),
      ]);
      setUsers(u);
      setAnons(a);
      setOverrides(ov);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadAll();
  }, [search]);

  const selectedObj =
    targetType === 'user'
      ? users.find((u) => u.id === selectedId)
      : anons.find((a) => a.id === selectedId);
  const currentTotal = selectedObj ? selectedObj.total_karma : 0;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !reason.trim()) return;
    setMsg(null);
    try {
      await adminApi.overrideKarma({
        target_type: targetType,
        target_id: Number(selectedId),
        delta: Number(delta),
        reason,
      });
      setReason('');
      setMsg('Karma override applied and logged to immutable AuditLog.');
      loadAll();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Override failed');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-mono font-black text-white">MANUAL KARMA OVERRIDES</h1>
        <p className="text-xs text-slate-400">
          Direct point adjustments bypass cooldowns and caps. Every action is permanently recorded in the Audit Log.
        </p>
      </div>

      <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-6 space-y-4">
        {msg && (
          <div className="rounded border border-[#00d4ff]/40 bg-[#00d4ff]/10 px-3 py-2 text-xs font-mono text-[#00d4ff]">
            {msg}
          </div>
        )}

        <form onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-2 gap-4 font-mono text-xs">
          <div>
            <label className="block text-[10px] text-slate-400 mb-1">TARGET TYPE</label>
            <div className="flex gap-2">
              {(['user', 'anonymous'] as const).map((t) => (
                <button
                  type="button"
                  key={t}
                  onClick={() => {
                    setTargetType(t);
                    setSelectedId('');
                  }}
                  className={`flex-1 py-2 rounded border uppercase ${
                    targetType === t
                      ? 'border-[#00d4ff] bg-[#00d4ff]/15 text-[#00d4ff] font-bold'
                      : 'border-[#1e2d3d] bg-[#0d1117] text-slate-400'
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-[10px] text-slate-400 mb-1">SEARCH TARGET</label>
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter gamertag or email..."
              className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
            />
          </div>

          <div>
            <label className="block text-[10px] text-slate-400 mb-1">SELECT TARGET</label>
            <select
              required
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value ? Number(e.target.value) : '')}
              className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
            >
              <option value="">-- Choose target --</option>
              {targetType === 'user'
                ? users.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.gamertag} ({u.total_karma} pts)
                    </option>
                  ))
                : anons.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.alias} ({a.total_karma} pts)
                    </option>
                  ))}
            </select>
          </div>

          <div>
            <label className="block text-[10px] text-slate-400 mb-1">POINT DELTA</label>
            <input
              type="number"
              required
              value={delta}
              onChange={(e) => setDelta(Number(e.target.value))}
              className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
            />
          </div>

          <div className="md:col-span-2">
            <label className="block text-[10px] text-slate-400 mb-1">MANDATORY REASON</label>
            <input
              type="text"
              required
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Explain why this manual adjustment is warranted..."
              className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
            />
          </div>

          <div className="md:col-span-2 flex items-center justify-between pt-2 border-t border-[#1e2d3d]">
            <div className="text-slate-400">
              {selectedObj ? (
                <>
                  Preview Balance:{' '}
                  <span className="text-slate-200">{currentTotal}</span> →{' '}
                  <span className="text-[#00ff88] font-bold">{currentTotal + delta}</span>
                </>
              ) : (
                'Select a target to preview new balance'
              )}
            </div>
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#00d4ff] text-[#080c10] font-black"
            >
              <Zap className="w-4 h-4" /> APPLY OVERRIDE
            </button>
          </div>
        </form>
      </div>

      {/* Recent Overrides */}
      <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1e2d3d] bg-[#0d1117] font-mono text-xs font-bold text-slate-200">
          RECENT OVERRIDES
        </div>
        <div className="divide-y divide-[#1e2d3d]/60 font-mono text-xs">
          {overrides.length === 0 ? (
            <div className="p-8 text-center text-slate-500">No overrides recorded.</div>
          ) : (
            overrides.map((ov) => (
              <div key={ov.id} className="p-4 flex items-center justify-between gap-4">
                <div>
                  <div className="text-slate-200">
                    <span className="text-amber-300">{ov.adminGamertag}</span> adjusted{' '}
                    <span className="text-[#00d4ff] font-bold">{ov.targetName}</span>
                    <span className="text-slate-500"> · {timeAgo(ov.created_at)}</span>
                  </div>
                  <div className="text-slate-400 mt-1">{ov.reason}</div>
                </div>
                <div className="text-right shrink-0">
                  <KarmaDelta delta={ov.delta} />
                  <div className="text-[10px] text-slate-500 mt-1">
                    {ov.old_total} → {ov.new_total}
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
