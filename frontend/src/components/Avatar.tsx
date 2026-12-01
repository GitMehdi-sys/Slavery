'use client';

import React from 'react';
import { Ghost } from 'lucide-react';

export function Avatar({
  name,
  avatarUrl,
  isRegistered = true,
  size = 'md',
}: {
  name: string;
  avatarUrl: string | null;
  isRegistered?: boolean;
  size?: 'sm' | 'md' | 'lg';
}) {
  const dims =
    size === 'lg' ? 'w-14 h-14 text-lg' : size === 'sm' ? 'w-8 h-8 text-xs' : 'w-10 h-10 text-sm';

  if (avatarUrl) {
    return (
      <img
        src={avatarUrl}
        alt={name}
        className={`${dims} rounded-full object-cover border border-[#1e2d3d] bg-[#0d1117]`}
      />
    );
  }

  if (!isRegistered) {
    return (
      <div
        className={`${dims} rounded-full border border-dashed border-slate-600 bg-[#0d1117] flex items-center justify-center text-slate-400`}
      >
        <Ghost className={size === 'lg' ? 'w-6 h-6' : 'w-4 h-4'} />
      </div>
    );
  }

  const initials = (name || '?').slice(0, 2).toUpperCase();
  return (
    <div
      className={`${dims} rounded-full border border-[#00d4ff]/40 bg-[#00d4ff]/10 flex items-center justify-center font-mono font-bold text-[#00d4ff]`}
    >
      {initials}
    </div>
  );
}
