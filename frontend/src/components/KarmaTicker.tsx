'use client';

import React from 'react';
import Link from 'next/link';
import { Activity } from 'lucide-react';
import type { KarmaTickerPayload } from '@/lib/types';
import { KarmaDelta, timeAgo } from './KarmaDelta';
import { Avatar } from './Avatar';

export function KarmaTicker({
  items,
  isConnected = true,
}: {
  items: KarmaTickerPayload[];
  isConnected?: boolean;
}) {
  return (
    <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] flex flex-col h-full">
      <div className="px-4 py-3 border-b border-[#1e2d3d] bg-[#0d1117] flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Activity className="w-4 h-4 text-[#00d4ff]" />
          <h3 className="text-xs font-mono font-bold tracking-wider text-slate-200">
            LIVE KARMA FEED
          </h3>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 text-[10px] font-mono ${
            isConnected ? 'text-[#00ff88]' : 'text-amber-400'
          }`}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              isConnected ? 'bg-[#00ff88] animate-pulse' : 'bg-amber-400'
            }`}
          />
          {isConnected ? 'LIVE WS' : 'RECONNECTING'}
        </span>
      </div>

      <div className="p-3 space-y-2.5 overflow-y-auto max-h-[540px]">
        {items.length === 0 ? (
          <div className="py-12 text-center font-mono text-xs text-slate-500">
            Waiting for live camera karma events...
          </div>
        ) : (
          items.map((item, idx) => (
            <Link
              key={`${item.identity.id}-${item.timestamp}-${idx}`}
              href={`/user/${encodeURIComponent(item.identity.id)}`}
              className="block p-3 rounded-lg border border-[#1e2d3d] bg-[#0d1117]/80 hover:border-[#00d4ff]/40 transition"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5 min-w-0">
                  <Avatar
                    name={item.identity.displayName}
                    avatarUrl={item.identity.avatarUrl}
                    isRegistered={item.identity.isRegistered}
                    size="sm"
                  />
                  <div className="min-w-0">
                    <div className="font-mono text-xs font-bold text-slate-100 truncate">
                      {item.identity.displayName}
                    </div>
                    <div className="text-[10px] font-mono text-slate-500">
                      {timeAgo(item.timestamp)}
                    </div>
                  </div>
                </div>
                <KarmaDelta delta={item.delta} />
              </div>
              <p className="mt-2 text-xs text-slate-300 leading-relaxed">
                {item.description}
              </p>
            </Link>
          ))
        )}
      </div>
    </div>
  );
}
