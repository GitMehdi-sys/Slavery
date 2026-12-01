'use client';

import React from 'react';
import Link from 'next/link';
import { Crown, Flame, Award } from 'lucide-react';
import type { LeaderboardEntry } from '@/lib/types';
import { Avatar } from './Avatar';
import { TierBadge } from './TierBadge';

export function Podium({ top3 }: { top3: LeaderboardEntry[] }) {
  if (!top3 || top3.length === 0) return null;

  const first = top3[0];
  const second = top3[1];
  const third = top3[2];

  const slots = [
    { entry: second, rank: 2, height: 'h-32', ring: 'border-slate-300/60', accent: 'text-slate-200', bg: 'from-slate-400/15 to-transparent' },
    { entry: first,  rank: 1, height: 'h-40', ring: 'border-amber-400/80', accent: 'text-amber-300', bg: 'from-amber-400/20 to-transparent' },
    { entry: third,  rank: 3, height: 'h-28', ring: 'border-orange-500/60', accent: 'text-orange-300', bg: 'from-orange-500/15 to-transparent' },
  ];

  return (
    <div className="grid grid-cols-3 gap-3 md:gap-5 items-end pt-4 pb-2">
      {slots.map(({ entry, rank, height, ring, accent, bg }) => {
        if (!entry) {
          return (
            <div key={rank} className={`${height} rounded-xl border border-dashed border-[#1e2d3d] bg-[#0d1117]/40 flex items-center justify-center text-xs font-mono text-slate-600`}>
              #{rank} VACANT
            </div>
          );
        }

        const ident = entry.identity;
        return (
          <Link
            key={ident.id}
            href={`/user/${encodeURIComponent(ident.id)}`}
            className="group flex flex-col items-center"
          >
            <div className="mb-2 flex flex-col items-center text-center">
              {rank === 1 && (
                <Crown className="w-6 h-6 text-amber-400 mb-1 animate-bounce" />
              )}
              <div className={`p-0.5 rounded-full border-2 ${ring} group-hover:scale-105 transition`}>
                <Avatar
                  name={ident.displayName}
                  avatarUrl={ident.avatarUrl}
                  isRegistered={ident.isRegistered}
                  size={rank === 1 ? 'lg' : 'md'}
                />
              </div>
              <div className="mt-2 font-mono text-xs md:text-sm font-bold text-slate-100 truncate max-w-[120px] md:max-w-[160px] group-hover:text-[#00d4ff]">
                {ident.displayName}
              </div>
              <div className="mt-1">
                <TierBadge tier={ident.tier} />
              </div>
            </div>

            <div
              className={`w-full ${height} rounded-t-xl border border-b-0 ${ring} bg-gradient-to-b ${bg} bg-[#111820] p-3 flex flex-col items-center justify-between transition group-hover:bg-[#15202b]`}
            >
              <span className={`font-mono text-lg md:text-2xl font-black ${accent}`}>
                #{rank}
              </span>
              <div className="text-center">
                <div className={`font-mono text-base md:text-xl font-bold ${entry.totalKarma >= 0 ? 'text-[#00ff88]' : 'text-[#ff3355]'}`}>
                  {entry.totalKarma}
                </div>
                <div className="flex items-center justify-center gap-2 text-[10px] font-mono text-slate-400 mt-0.5">
                  <span className="inline-flex items-center gap-0.5">
                    <Flame className="w-3 h-3 text-amber-400" /> {ident.streakDays}d
                  </span>
                  <span className="inline-flex items-center gap-0.5">
                    <Award className="w-3 h-3 text-[#00d4ff]" /> {ident.achievementCount}
                  </span>
                </div>
              </div>
            </div>
          </Link>
        );
      })}
    </div>
  );
}
