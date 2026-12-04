'use client';

import React, { useEffect, useState, useCallback } from 'react';
import { Video, Plus, Trash2, Cpu, Maximize2, X } from 'lucide-react';
import { adminApi, cctvApi } from '@/lib/api';
import { useAdminCockpitWS } from '@/lib/websocket';
import { useAuth } from '@/lib/auth-context';
import type { DashboardStats, EdgeNode, NodeHealthPayload, WSMessage } from '@/lib/types';

function SecureMjpeg({ nodeId, streamId, name, className }: { nodeId: string; streamId: number; name: string; className: string }) {
  const [feedUrl, setFeedUrl] = useState('');
  useEffect(() => {
    let active = true;
    setFeedUrl('');
    cctvApi.getFeedToken(nodeId, streamId).then(({ token }) => {
      if (active) setFeedUrl(`${cctvApi.getMjpegUrl(nodeId, streamId)}?token=${encodeURIComponent(token)}`);
    }).catch(() => setFeedUrl(''));
    return () => { active = false; };
  }, [nodeId, streamId]);
  return feedUrl
    ? <img src={feedUrl} alt={name} className={className} />
    : <div className="text-xs text-slate-500">Sign in to view this camera</div>;
}

export default function LiveCameraGridPage() {
  const { isSuperAdmin } = useAuth();
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [dbNodes, setDbNodes] = useState<EdgeNode[]>([]);
  const [newStreamUrl, setNewStreamUrl] = useState('');
  const [assignUrl, setAssignUrl] = useState('');
  const [assignNode, setAssignNode] = useState('');
  const [fullscreenFeed, setFullscreenFeed] = useState<{
    nodeId: string;
    streamId: number;
    name: string;
  } | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, n] = await Promise.all([cctvApi.getStats(), adminApi.getAdminNodes()]);
      setStats(s);
      setDbNodes(n);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 3000);
    return () => clearInterval(id);
  }, [load]);

  const handleWs = useCallback((msg: WSMessage) => {
    if (msg.event === 'NODE_HEALTH') {
      const h = msg.data as NodeHealthPayload;
      setStats((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          nodes: prev.nodes.map((n) =>
            n.node_id === h.nodeId
              ? {
                  ...n,
                  cpu_pct: h.cpuPct,
                  ram_pct: h.ramPct,
                  avg_fps: h.avgFps,
                  stream_count: h.streamCount,
                  status: h.status,
                }
              : n
          ),
        };
      });
    }
  }, []);

  useAdminCockpitWS(isSuperAdmin, handleWs);

  const handleAddStream = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newStreamUrl.trim()) return;
    await cctvApi.addStream(newStreamUrl.trim());
    setNewStreamUrl('');
    load();
  };

  const handleAssign = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignUrl || !assignNode) return;
    await cctvApi.assignStream(assignUrl, assignNode);
    load();
  };

  const nodes = stats?.nodes || dbNodes;
  const pool = stats?.stream_pool || {};
  const streamStats = stats?.stream_stats || {};

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-mono font-black text-white">LIVE CAMERA GRID & EDGE NODES</h1>
        <p className="text-xs text-slate-400">
          Real-time MJPEG feeds, stream pool routing, and edge node hardware telemetry.
        </p>
      </div>

      {/* Stream Pool Controls */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <form
          onSubmit={handleAddStream}
          className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-4 flex gap-2 font-mono text-xs"
        >
          <input
            type="text"
            value={newStreamUrl}
            onChange={(e) => setNewStreamUrl(e.target.value)}
            placeholder="RTSP URL or authorized local video path"
            className="flex-1 bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
          />
          <button
            type="submit"
            className="inline-flex items-center gap-1 px-4 py-2 rounded bg-[#00d4ff] text-[#080c10] font-black"
          >
            <Plus className="w-4 h-4" /> ADD STREAM
          </button>
        </form>

        <form
          onSubmit={handleAssign}
          className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-4 flex flex-wrap gap-2 font-mono text-xs"
        >
          <select
            value={assignUrl}
            onChange={(e) => setAssignUrl(e.target.value)}
            className="flex-1 bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
          >
            <option value="">-- Select Stream --</option>
            {Object.keys(pool).map((u) => (
              <option key={u} value={u}>
                {u}
              </option>
            ))}
          </select>
          <select
            value={assignNode}
            onChange={(e) => setAssignNode(e.target.value)}
            className="bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
          >
            <option value="">-- Select Node --</option>
            {nodes.map((n) => (
              <option key={n.node_id} value={n.node_id}>
                {n.node_id}
              </option>
            ))}
          </select>
          <button
            type="submit"
            className="px-4 py-2 rounded bg-[#00ff88] text-[#080c10] font-black"
          >
            ASSIGN
          </button>
        </form>
      </div>

      {/* Edge Nodes Row */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {nodes.map((node) => (
          <div
            key={node.node_id}
            className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-4 font-mono text-xs space-y-2"
          >
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 font-bold text-white">
                <Cpu className="w-4 h-4 text-[#00d4ff]" /> {node.node_id}
              </span>
              <span
                className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                  node.status === 'online'
                    ? 'bg-[#00ff88]/15 text-[#00ff88]'
                    : 'bg-[#ff3355]/15 text-[#ff3355]'
                }`}
              >
                {node.status.toUpperCase()}
              </span>
            </div>
            <div className="text-slate-400">
              CPU: {node.cpu_pct.toFixed(0)}% · RAM: {node.ram_pct.toFixed(0)}% · FPS:{' '}
              {node.avg_fps.toFixed(1)}
            </div>
          </div>
        ))}
      </div>

      {/* MJPEG Streams Grid */}
      {Object.keys(streamStats).length === 0 ? (
        <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-12 text-center font-mono text-xs text-slate-500">
          <Video className="w-8 h-8 mx-auto mb-2 text-slate-600" />
          No active camera streams broadcasting frames.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {Object.entries(streamStats).map(([key, s]) => (
            <div
              key={key}
              className="rounded-xl border border-[#1e2d3d] bg-[#111820] overflow-hidden"
            >
              <div className="px-4 py-2.5 border-b border-[#1e2d3d] bg-[#0d1117] flex items-center justify-between font-mono text-xs">
                <span className="text-[#00d4ff] font-bold">
                  {s.node_id} · {s.stream_name}
                </span>
                <div className="flex items-center gap-3">
                  <span className="text-[#00ff88]">{s.fps.toFixed(1)} FPS</span>
                  <button
                    onClick={() =>
                      setFullscreenFeed({
                        nodeId: s.node_id,
                        streamId: s.stream_id,
                        name: s.stream_name,
                      })
                    }
                    className="text-slate-400 hover:text-white"
                  >
                    <Maximize2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
              <div className="bg-black aspect-video flex items-center justify-center">
                <SecureMjpeg nodeId={s.node_id} streamId={s.stream_id} name={s.stream_name} className="w-full h-full object-contain" />
              </div>
              <div className="px-4 py-2 flex items-center justify-between text-[11px] font-mono text-slate-400">
                <span>Model: {s.model_ms.toFixed(1)}ms</span>
                <span>E2E: {s.e2e_ms.toFixed(1)}ms</span>
                <button
                  onClick={() => cctvApi.removeStream(s.stream_name).then(load)}
                  className="text-[#ff3355] hover:underline inline-flex items-center gap-1"
                >
                  <Trash2 className="w-3 h-3" /> Remove
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {fullscreenFeed && (
        <div className="fixed inset-0 z-50 bg-black/90 flex flex-col p-6">
          <div className="flex items-center justify-between mb-4 font-mono text-sm">
            <span className="text-[#00d4ff] font-bold">
              {fullscreenFeed.nodeId} — {fullscreenFeed.name}
            </span>
            <button
              onClick={() => setFullscreenFeed(null)}
              className="p-2 rounded bg-[#111820] text-slate-300 hover:text-white"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
          <div className="flex-1 flex items-center justify-center">
            <SecureMjpeg nodeId={fullscreenFeed.nodeId} streamId={fullscreenFeed.streamId} name={fullscreenFeed.name} className="max-h-full max-w-full object-contain" />
          </div>
        </div>
      )}
    </div>
  );
}
