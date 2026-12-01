'use client';

import React from 'react';

export function KarmaDelta({
  delta,
  className = '',
}: {
  delta: number;
  className?: string;
}) {
  const positive = delta > 0;
  const zero = delta === 0;
  const color = zero
    ? 'text-slate-400 bg-slate-800/60 border-slate-700'
    : positive
      ? 'text-[#00ff88] bg-[#00ff88]/10 border-[#00ff88]/40'
      : 'text-[#ff3355] bg-[#ff3355]/10 border-[#ff3355]/40';

  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded font-mono text-xs font-bold border ${color} ${className}`}
    >
      {positive ? `+${delta}` : `${delta}`}
    </span>
  );
}

export function timeAgo(iso: string): string {
  const ts = new Date(iso).getTime();
  if (Number.isNaN(ts)) return 'just now';
  const diff = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diff < 10) return 'just now';
  if (diff < 60) return `${diff}s ago`;
  const mins = Math.floor(diff / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}
