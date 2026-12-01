'use client';

import React, { useState, useEffect, useCallback } from 'react';
import { Trophy, TrendingDown, RefreshCw } from 'lucide-react';
import { Navbar } from '@/components/Navbar';
import { Podium } from '@/components/Podium';
import { LeaderboardTable } from '@/components/LeaderboardTable';
import { KarmaTicker } from '@/components/KarmaTicker';
import { karmaApi } from '@/lib/api';
import { useLeaderboardWS } from '@/lib/websocket';
import type { KarmaTickerPayload, LeaderboardEntry, WSMessage } from '@/lib/types';

export default function LeaderboardPage() {
  const [entries, setEntries] = useState<LeaderboardEntry[]>([]);
  const [ticker, setTicker] = useState<KarmaTickerPayload[]>([]);
  const [period, setPeriod] = useState<'all' | 'week' | 'month'>('all');
  const [boardType, setBoardType] = useState<'top' | 'bottom'>('top');
  const [loading, setLoading] = useState(true);
  const [highlighted, setHighlighted] = useState<Record<string, 'up' | 'down'>>({});

  const loadLeaderboard = useCallback(async () => {
    try {
      const res = await karmaApi.getLeaderboard(period, boardType);
      setEntries(res.results || []);
    } catch (err) {
      console.warn('Leaderboard load failed:', err);
    } finally {
      setLoading(false);
    }
  }, [period, boardType]);

  useEffect(() => {
    setLoading(true);
    loadLeaderboard();
  }, [loadLeaderboard]);

  const handleWsMessage = useCallback(
    (msg: WSMessage) => {
      if (msg.event === 'LEADERBOARD_UPDATE' && period === 'all' && boardType === 'top') {
        const updated = msg.data as LeaderboardEntry[];
        if (Array.isArray(updated)) {
          setEntries(updated);
        }
      } else if (msg.event === 'KARMA_TICKER') {
        const item = msg.data as KarmaTickerPayload;
        setTicker((prev) => [item, ...prev].slice(0, 20));
        setHighlighted((prev) => ({
          ...prev,
          [item.identity.id]: item.delta >= 0 ? 'up' : 'down',
        }));
        setTimeout(() => {
          setHighlighted((prev) => {
            const copy = { ...prev };
            delete copy[item.identity.id];
            return copy;
          });
        }, 2000);
        loadLeaderboard();
      }
    },
    [period, boardType, loadLeaderboard]
  );

  const { isConnected } = useLeaderboardWS(handleWsMessage);

  return (
    <div className="min-h-screen bg-[#080c10] text-slate-200 flex flex-col">
      <Navbar />

      <main className="max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 relative z-10 space-y-6">
        {/* Hero Header + Filter Controls */}
        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border border-[#1e2d3d] bg-[#111820] rounded-xl p-5">
          <div>
            <div className="text-[10px] font-mono tracking-widest text-[#00d4ff] uppercase">
              Real-Time Civic Reputation Grid
            </div>
            <h1 className="text-2xl font-mono font-black text-white mt-1">
              PUBLIC KARMA LEADERBOARD
            </h1>
            <p className="text-xs text-slate-400 mt-1">
              Cameras evaluate public actions in real time. Register in the mobile app to claim your anonymous history.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Top / Bottom toggle */}
            <div className="inline-flex rounded-lg border border-[#1e2d3d] bg-[#0d1117] p-0.5">
              <button
                onClick={() => setBoardType('top')}
                className={`inline-flex items-center gap-1 px-3 py-1.5 rounded-md font-mono text-xs transition ${
                  boardType === 'top'
                    ? 'bg-[#00ff88]/15 text-[#00ff88] font-bold'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <Trophy className="w-3.5 h-3.5" /> Top Citizens
              </button>
              <button
                onClick={() => setBoardType('bottom')}
                className={`inline-flex items-center gap-1 px-3 py-1.5 rounded-md font-mono text-xs transition ${
                  boardType === 'bottom'
                    ? 'bg-[#ff3355]/15 text-[#ff3355] font-bold'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <TrendingDown className="w-3.5 h-3.5" /> Hall of Shame
              </button>
            </div>

            {/* Period selector */}
            <div className="inline-flex rounded-lg border border-[#1e2d3d] bg-[#0d1117] p-0.5">
              {(['all', 'month', 'week'] as const).map((p) => (
                <button
                  key={p}
                  onClick={() => setPeriod(p)}
                  className={`px-2.5 py-1.5 rounded-md font-mono text-xs uppercase transition ${
                    period === p
                      ? 'bg-[#00d4ff]/15 text-[#00d4ff] font-bold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {p}
                </button>
              ))}
            </div>

            <button
              onClick={loadLeaderboard}
              className="p-2 rounded-lg border border-[#1e2d3d] bg-[#0d1117] text-slate-400 hover:text-[#00d4ff] transition"
              title="Refresh leaderboard"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Main Split: Podium + Table (left) and Live Ticker (right) */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
          <div className="lg:col-span-2 space-y-6">
            {boardType === 'top' && entries.length > 0 && (
              <div className="rounded-xl border border-[#1e2d3d] bg-[#0d1117]/80 p-4">
                <Podium top3={entries.slice(0, 3)} />
              </div>
            )}
            <LeaderboardTable
              entries={entries}
              loading={loading}
              highlightedIds={highlighted}
            />
          </div>

          <div className="lg:col-span-1">
            <KarmaTicker items={ticker} isConnected={isConnected} />
          </div>
        </div>
      </main>
    </div>
  );
}
