'use client';

import React from 'react';
import { IdentityTier } from '@/lib/types';

const TIER_STYLES: Record<IdentityTier, { label: string; cls: string }> = {
  paragon: {
    label: 'PARAGON',
    cls: 'bg-amber-500/15 text-amber-300 border-amber-400/40',
  },
  guardian: {
    label: 'GUARDIAN',
    cls: 'bg-sky-500/15 text-sky-300 border-sky-400/40',
  },
  citizen: {
    label: 'CITIZEN',
    cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-400/40',
  },
  delinquent: {
    label: 'DELINQUENT',
    cls: 'bg-orange-500/15 text-orange-300 border-orange-400/40',
  },
  troublemaker: {
    label: 'TROUBLEMAKER',
    cls: 'bg-rose-500/15 text-rose-300 border-rose-400/40',
  },
  outlaw: {
    label: 'OUTLAW',
    cls: 'bg-red-600/20 text-red-400 border-red-500/50',
  },
};

export function TierBadge({ tier }: { tier: IdentityTier }) {
  const cfg = TIER_STYLES[tier] || TIER_STYLES.citizen;
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold tracking-wider border ${cfg.cls}`}
    >
      {cfg.label}
    </span>
  );
}
