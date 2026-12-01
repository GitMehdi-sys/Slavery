'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { Activity, Eye, Users, Zap, UserSearch } from 'lucide-react';
import { adminApi } from '@/lib/api';
import { useAdminCockpitWS } from '@/lib/websocket';
import { useAuth } from '@/lib/auth-context';
import type { AdminDashboardStats, WSMessage } from '@/lib/types';
import { timeAgo } from '@/components/KarmaDelta';

export default function AdminDashboardPage() {
  const { isSuperAdmin } = useAuth();
  const [stats, setStats] = useState<AdminDashboardStats | null>(null);
  const [liveDetections, setLiveDetections] = useState<
    AdminDashboardStats['recent_detections']
  >([]);

  useEffect(() => {
    adminApi
      .getStats()
      .then((res) => {
        setStats(res);
        setLiveDetections(res.recent_detections || []);
      })
      .catch(() => {});
  }, []);

  const handleWs = useCallback((msg: WSMessage) => {
    if (msg.event === 'LIVE_DETECTION') {
      const det = msg.data as {
        detectionId: number;
        nodeId: string;
        streamId: number;
        trackId: number;
        action: string;
        confidence: number;
        identity: string;
        timestamp: string;
      };
      setLiveDetections((prev) =>
        [
          {
            id: det.detectionId,
            nodeId: det.nodeId,
            streamId: det.streamId,
            trackId: det.trackId,
            action: det.action,
            confidence: det.confidence,
            identity: det.identity,
            timestamp: det.timestamp,
          },
          ...prev,
        ].slice(0, 20)
      );
    }
  }, []);

  useAdminCockpitWS(isSuperAdmin, handleWs);

  const hourly = stats?.hourly_karma || [];
  const maxHourly = Math.max(1, ...hourly.map((h) => h.transactions));

  const kpis = [
    {
      label: 'DETECTIONS TODAY',
      value: stats?.detections_today ?? 0,
      icon: Eye,
      color: 'text-[#00d4ff]',
    },
    {
      label: 'NEW USERS TODAY',
      value: stats?.new_users_today ?? 0,
      icon: Users,
      color: 'text-[#00ff88]',
    },
    {
      label: 'KARMA TX TODAY',
      value: stats?.karma_transactions_today ?? 0,
      icon: Zap,
      color: 'text-amber-300',
    },
    {
      label: 'UNCLAIMED INCONNUS',
      value: stats?.unclaimed_identities ?? 0,
      icon: UserSearch,
      color: 'text-rose-400',
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-mono font-black text-white">COCKPIT OVERVIEW</h1>
        <p className="text-xs text-slate-400">
          Real-time surveillance throughput, scoring activity, and live detection stream.
        </p>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {kpis.map(({ label, value, icon: Icon, color }) => (
          <div key={label} className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-4">
            <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
              <span>{label}</span>
              <Icon className={`w-4 h-4 ${color}`} />
            </div>
            <div className={`text-3xl font-mono font-black mt-2 ${color}`}>{value}</div>
          </div>
        ))}
      </div>

      {/* 24h Karma Activity Chart */}
      <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-5">
        <div className="flex items-center gap-2 text-xs font-mono font-bold text-slate-200 mb-4">
          <Activity className="w-4 h-4 text-[#00d4ff]" />
          <span>KARMA EVENTS — LAST 24 HOURS</span>
        </div>
        <div className="h-36 flex items-end gap-1.5">
          {hourly.map((bucket) => {
            const pct = Math.max(4, Math.round((bucket.transactions / maxHourly) * 100));
            return (
              <div
                key={bucket.hour}
                className="flex-1 flex flex-col items-center justify-end h-full group"
                title={`${bucket.hour}: ${bucket.transactions} events`}
              >
                <div
                  style={{ height: `${pct}%` }}
                  className="w-full rounded-t bg-[#00d4ff]/60 group-hover:bg-[#00ff88] transition-all"
                />
                <span className="text-[9px] font-mono text-slate-500 mt-1 hidden md:block">
                  {bucket.hour.slice(0, 2)}
                </span>
              </div>
            );
          })}
        </div>
      </div>

      {/* Live Detection Feed */}
      <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1e2d3d] bg-[#0d1117] font-mono text-xs font-bold text-slate-200">
          LIVE DETECTION FEED (LATEST 20)
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs font-mono">
            <thead className="border-b border-[#1e2d3d] text-[10px] text-slate-400 bg-[#0d1117]/60">
              <tr>
                <th className="py-2.5 px-4">Node / Stream</th>
                <th className="py-2.5 px-4">Identity</th>
                <th className="py-2.5 px-4">Action</th>
                <th className="py-2.5 px-4">Confidence</th>
                <th className="py-2.5 px-4 text-right">Time</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1e2d3d]/60">
              {liveDetections.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-8 text-center text-slate-500">
                    Waiting for incoming edge detections...
                  </td>
                </tr>
              ) : (
                liveDetections.map((d) => (
                  <tr key={`${d.id}-${d.timestamp}`} className="hover:bg-[#16202b]">
                    <td className="py-2.5 px-4 text-[#00d4ff]">
                      {d.nodeId}:S{d.streamId} (#{d.trackId})
                    </td>
                    <td className="py-2.5 px-4 text-slate-200">{d.identity}</td>
                    <td className="py-2.5 px-4 uppercase text-amber-300">{d.action}</td>
                    <td className="py-2.5 px-4 text-slate-300">
                      {(d.confidence * 100).toFixed(0)}%
                    </td>
                    <td className="py-2.5 px-4 text-right text-slate-500">
                      {timeAgo(d.timestamp)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
