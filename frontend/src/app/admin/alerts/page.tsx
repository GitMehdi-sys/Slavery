'use client';

import React, { useEffect, useState } from 'react';
import { Bell, Send, Smartphone } from 'lucide-react';
import { adminApi } from '@/lib/api';
import type { AlertItem, AlertLevel, UserProfile } from '@/lib/types';
import { timeAgo } from '@/components/KarmaDelta';

export default function AlertDispatchPage() {
  const [users, setUsers] = useState<UserProfile[]>([]);
  const [sentAlerts, setSentAlerts] = useState<AlertItem[]>([]);
  const [targetType, setTargetType] = useState<'all' | 'specific' | 'low_karma'>('all');
  const [targetUserId, setTargetUserId] = useState<number | ''>('');
  const [level, setLevel] = useState<AlertLevel>('info');
  const [title, setTitle] = useState('');
  const [message, setMessage] = useState('');
  const [sendPush, setSendPush] = useState(true);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const load = () => {
    adminApi.getUsers().then(setUsers).catch(() => {});
    adminApi.getSentAlerts().then(setSentAlerts).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg(null);
    try {
      await adminApi.sendAlert({
        target_type: targetType,
        target_user_id: targetType === 'specific' ? Number(targetUserId) : undefined,
        level,
        title,
        message,
        send_push: sendPush,
      });
      setStatusMsg('Alert dispatched via WebSocket & FCM.');
      setTitle('');
      setMessage('');
      load();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : 'Failed to send alert');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-mono font-black text-white">ALERT DISPATCHER</h1>
        <p className="text-xs text-slate-400">
          Broadcast real-time notifications to mobile apps and WebSocket feeds (2FA protected).
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Form */}
        <form
          onSubmit={handleSend}
          className="lg:col-span-2 rounded-xl border border-[#1e2d3d] bg-[#111820] p-6 space-y-4 font-mono text-xs"
        >
          {statusMsg && (
            <div className="rounded border border-[#00d4ff]/40 bg-[#00d4ff]/10 px-3 py-2 text-[#00d4ff]">
              {statusMsg}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">AUDIENCE</label>
              <select
                value={targetType}
                onChange={(e) => setTargetType(e.target.value as typeof targetType)}
                className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
              >
                <option value="all">All Registered Users</option>
                <option value="specific">Specific User</option>
                <option value="low_karma">Low Karma Users (&lt; 0)</option>
              </select>
            </div>

            <div>
              <label className="block text-[10px] text-slate-400 mb-1">SEVERITY LEVEL</label>
              <select
                value={level}
                onChange={(e) => setLevel(e.target.value as AlertLevel)}
                className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
              >
                <option value="info">Info</option>
                <option value="warning">Warning</option>
                <option value="critical">Critical</option>
              </select>
            </div>
          </div>

          {targetType === 'specific' && (
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">TARGET USER</label>
              <select
                required
                value={targetUserId}
                onChange={(e) => setTargetUserId(e.target.value ? Number(e.target.value) : '')}
                className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
              >
                <option value="">-- Select citizen --</option>
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.gamertag} ({u.total_karma} karma)
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className="block text-[10px] text-slate-400 mb-1">TITLE</label>
            <input
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Civic Compliance Notice"
              className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
            />
          </div>

          <div>
            <label className="block text-[10px] text-slate-400 mb-1">MESSAGE</label>
            <textarea
              required
              rows={3}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder="Write alert content..."
              className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
            />
          </div>

          <label className="inline-flex items-center gap-2 text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={sendPush}
              onChange={(e) => setSendPush(e.target.checked)}
              className="accent-[#00d4ff]"
            />
            <span>Also send Firebase Cloud Messaging (FCM) push notification</span>
          </label>

          <div className="pt-2">
            <button
              type="submit"
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-[#00d4ff] text-[#080c10] font-black"
            >
              <Send className="w-4 h-4" /> DISPATCH ALERT
            </button>
          </div>
        </form>

        {/* Live Mobile Preview */}
        <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 text-xs font-mono font-bold text-slate-300 mb-4">
              <Smartphone className="w-4 h-4 text-[#00d4ff]" />
              <span>MOBILE PUSH PREVIEW</span>
            </div>

            <div className="rounded-2xl border border-[#1e2d3d] bg-[#080c10] p-4 space-y-2">
              <div className="flex items-center justify-between text-[10px] font-mono text-slate-500">
                <span className="inline-flex items-center gap-1">
                  <Bell className="w-3 h-3 text-[#00d4ff]" /> SLAVERY MOBILE
                </span>
                <span>now</span>
              </div>
              <div
                className={`text-xs font-bold ${
                  level === 'critical'
                    ? 'text-[#ff3355]'
                    : level === 'warning'
                      ? 'text-amber-300'
                      : 'text-[#00d4ff]'
                }`}
              >
                {title || 'Alert Title Preview'}
              </div>
              <p className="text-xs text-slate-300 leading-relaxed">
                {message || 'Your message will appear here on citizen devices.'}
              </p>
            </div>
          </div>

          <div className="text-[10px] font-mono text-slate-500 mt-4">
            Audience: {targetType.toUpperCase()} · Push: {sendPush ? 'ON' : 'OFF'}
          </div>
        </div>
      </div>

      {/* Dispatched History */}
      <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1e2d3d] bg-[#0d1117] font-mono text-xs font-bold">
          RECENT DISPATCHED ALERTS
        </div>
        <div className="divide-y divide-[#1e2d3d]/60">
          {sentAlerts.map((a) => (
            <div key={a.id} className="p-4 flex items-center justify-between gap-4 text-xs font-mono">
              <div>
                <div className="font-bold text-white">
                  [{a.level.toUpperCase()}] {a.title}{' '}
                  <span className="text-slate-500 font-normal">
                    → {a.isBroadcast ? 'ALL USERS' : a.targetUser || 'Target'}
                  </span>
                </div>
                <div className="text-slate-400 mt-1">{a.message}</div>
              </div>
              <div className="text-slate-500 shrink-0">{timeAgo(a.createdAt)}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
