'use client';

import React from 'react';
import Link from 'next/link';
import { Flame, Award, ChevronRight } from 'lucide-react';
import type { LeaderboardEntry } from '@/lib/types';
import { Avatar } from './Avatar';
import { TierBadge } from './TierBadge';
import { KarmaDelta } from './KarmaDelta';

export function LeaderboardTable({
  entries,
  loading,
  highlightedIds = {},
}: {
  entries: LeaderboardEntry[];
  loading: boolean;
  highlightedIds?: Record<string, 'up' | 'down'>;
}) {
  if (loading && entries.length === 0) {
    return (
      <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-8 text-center font-mono text-xs text-slate-400">
        SYNCING KARMA LEDGER...
      </div>
    );
  }

  if (entries.length === 0) {
    return (
      <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-8 text-center font-mono text-xs text-slate-500">
        No ranked citizens or anonymous identities recorded yet.
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-[#1e2d3d] bg-[#0d1117] text-[10px] font-mono uppercase tracking-wider text-slate-400">
              <th className="py-3 px-4 w-16">Rank</th>
              <th className="py-3 px-4">Citizen</th>
              <th className="py-3 px-4">Tier</th>
              <th className="py-3 px-4 text-center hidden sm:table-cell">Streak / Badges</th>
              <th className="py-3 px-4 text-right">Weekly</th>
              <th className="py-3 px-4 text-right">Total Karma</th>
              <th className="py-3 px-3 w-8"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1e2d3d]/60">
            {entries.map((entry) => {
              const ident = entry.identity;
              const flash = highlightedIds[ident.id];
              const rowBg =
                flash === 'up'
                  ? 'bg-[#00ff88]/10'
                  : flash === 'down'
                    ? 'bg-[#ff3355]/10'
                    : 'hover:bg-[#16202b]';

              return (
                <tr key={ident.id} className={`transition-colors duration-500 ${rowBg}`}>
                  <td className="py-3 px-4 font-mono text-sm font-bold text-slate-300">
                    #{entry.rank}
                  </td>
                  <td className="py-3 px-4">
                    <Link
                      href={`/user/${encodeURIComponent(ident.id)}`}
                      className="flex items-center gap-3 group"
                    >
                      <Avatar
                        name={ident.displayName}
                        avatarUrl={ident.avatarUrl}
                        isRegistered={ident.isRegistered}
                        size="sm"
                      />
                      <div>
                        <div className="font-mono text-sm font-semibold text-slate-100 group-hover:text-[#00d4ff] transition">
                          {ident.displayName}
                        </div>
                        <div className="text-[10px] font-mono text-slate-500">
                          {ident.isRegistered ? 'Verified Citizen' : 'Unclaimed Identity'}
                        </div>
                      </div>
                    </Link>
                  </td>
                  <td className="py-3 px-4">
                    <TierBadge tier={ident.tier} />
                  </td>
                  <td className="py-3 px-4 text-center hidden sm:table-cell">
                    <div className="inline-flex items-center gap-3 text-xs font-mono text-slate-400">
                      <span className="inline-flex items-center gap-1">
                        <Flame className="w-3.5 h-3.5 text-amber-400" /> {ident.streakDays}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <Award className="w-3.5 h-3.5 text-[#00d4ff]" /> {ident.achievementCount}
                      </span>
                    </div>
                  </td>
                  <td className="py-3 px-4 text-right">
                    <KarmaDelta delta={entry.weeklyDelta} />
                  </td>
                  <td className="py-3 px-4 text-right">
                    <span
                      className={`font-mono text-base font-bold ${
                        entry.totalKarma >= 0 ? 'text-[#00ff88]' : 'text-[#ff3355]'
                      }`}
                    >
                      {entry.totalKarma}
                    </span>
                  </td>
                  <td className="py-3 px-3 text-right">
                    <Link href={`/user/${encodeURIComponent(ident.id)}`} className="text-slate-500 hover:text-[#00d4ff]">
                      <ChevronRight className="w-4 h-4" />
                    </Link>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
