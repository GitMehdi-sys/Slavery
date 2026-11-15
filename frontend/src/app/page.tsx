"use client";

import React, { useState, useEffect, useCallback } from "react";
import { cctvApi } from "@/lib/api";
import { useCctvWebSocket } from "@/lib/websocket";
import { DashboardStats, Alert, EdgeNode, WebSocketMessage } from "@/lib/types";

export default function DashboardPage() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [selectedNode, setSelectedNode] = useState<string | null>(null);
  const [newStreamUrl, setNewStreamUrl] = useState("");
  const [assignStreamUrl, setAssignStreamUrl] = useState("");
  const [assignNodeId, setAssignNodeId] = useState("");
  const [clock, setClock] = useState("--:--:--");

  // Real-time WebSocket handler
  const handleWebSocketMessage = useCallback((msg: WebSocketMessage) => {
    if (msg.type === "new_alert") {
      setAlerts((prev) => [msg.alert, ...prev].slice(0, 100));
    } else if (msg.type === "stats_update" || msg.type === "initial_state") {
      setStats((prev) => ({
        ...prev,
        nodes: msg.nodes,
        stream_pool: msg.stream_pool,
        stream_stats: msg.stream_stats,
        latest_detections: "latest_detections" in msg ? msg.latest_detections : prev?.latest_detections || {},
        alert_count: "alert_count" in msg ? msg.alert_count : prev?.alert_count || 0,
        server_time: msg.server_time,
      }));
    }
  }, []);

  const { isConnected } = useCctvWebSocket(handleWebSocketMessage);

  // Poll fallback / initial load
  const loadData = async () => {
    try {
      const [statsData, alertsData] = await Promise.all([
        cctvApi.getStats(),
        cctvApi.getAlerts(),
      ]);
      setStats(statsData);
      setAlerts(alertsData.alerts || []);
    } catch (err) {
      console.warn("Failed to fetch CCTV stats:", err);
    }
  };

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 2000);
    return () => clearInterval(interval);
  }, []);

  // Clock
  useEffect(() => {
    const timer = setInterval(() => {
      setClock(new Date().toLocaleTimeString("en-GB", { hour12: false }));
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  // Actions
  const handleAddStream = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newStreamUrl.trim()) return;
    try {
      await cctvApi.addStream(newStreamUrl.trim());
      setNewStreamUrl("");
      loadData();
    } catch (err) {
      alert("Error adding stream: " + err);
    }
  };

  const handleRemoveStream = async (url: string) => {
    if (!confirm(`Remove stream ${url}?`)) return;
    try {
      await cctvApi.removeStream(url);
      loadData();
    } catch (err) {
      alert("Error removing stream: " + err);
    }
  };

  const handleAssignStream = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignStreamUrl || !assignNodeId) return;
    try {
      await cctvApi.assignStream(assignStreamUrl, assignNodeId);
      loadData();
    } catch (err) {
      alert("Error assigning stream: " + err);
    }
  };

  const handleClearAlerts = async () => {
    try {
      await cctvApi.clearAlerts();
      setAlerts([]);
    } catch (err) {
      alert("Error clearing alerts: " + err);
    }
  };

  const nodes = stats?.nodes || [];
  const pool = stats?.stream_pool || {};
  const streamStats = stats?.stream_stats || {};
  const onlineNodes = nodes.filter((n) => n.status === "online");
  const activeStreamsCount = Object.values(pool).filter(Boolean).length;

  const fpsValues = Object.values(streamStats).map((s) => s.fps).filter((f) => f > 0);
  const avgFps = fpsValues.length
    ? (fpsValues.reduce((a, b) => a + b, 0) / fpsValues.length).toFixed(1)
    : "0.0";

  return (
    <div className="flex flex-col h-screen w-screen overflow-hidden bg-background">
      {/* Header */}
      <header className="relative z-10 flex items-center justify-between px-6 h-14 bg-surface/90 border-b border-border shrink-0">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg border border-accent flex items-center justify-center text-sm shadow-[0_0_12px_rgba(0,212,255,0.3)]">
            📡
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-widest uppercase text-accent">
              CCTV Command Center
            </h1>
            <p className="text-[9px] text-gray-500 font-mono">
              Django 6.x REST + Next.js 15 Full-Stack HAR
            </p>
          </div>
        </div>

        <div className="flex items-center gap-6 font-mono text-xs">
          <div className="flex items-center gap-2">
            <span
              className={`w-2 h-2 rounded-full ${
                isConnected ? "bg-statusGreen animate-ping" : "bg-statusWarn"
              }`}
            />
            <span className="text-gray-400">
              {isConnected ? "WS Live" : "Polling"}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`w-2 h-2 rounded-full ${
                onlineNodes.length ? "bg-statusGreen" : "bg-statusDanger"
              }`}
            />
            <span>{onlineNodes.length} nodes</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-accent" />
            <span>{activeStreamsCount} streams</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-statusWarn" />
            <span>{alerts.length} alerts</span>
          </div>
          <div className="text-accent tracking-widest pl-2">{clock}</div>
        </div>
      </header>

      {/* Main 3-Column Layout */}
      <div className="flex flex-1 overflow-hidden">
        {/* Left Sidebar: Nodes & Pool */}
        <aside className="w-72 bg-surface border-r border-border flex flex-col shrink-0 overflow-y-auto p-4 space-y-4">
          <div>
            <h2 className="text-[10px] font-mono tracking-widest text-accent uppercase pb-2 border-b border-border mb-3 flex items-center gap-2">
              <span className="w-1 h-3 bg-accent inline-block" /> Node Status
            </h2>
            {nodes.length === 0 ? (
              <p className="text-xs text-gray-500 font-mono text-center py-6">
                Waiting for edge nodes...<br />
                Run cctv_agent to connect.
              </p>
            ) : (
              <div className="space-y-3">
                {nodes.map((node) => (
                  <div
                    key={node.node_id}
                    onClick={() => setSelectedNode(node.node_id === selectedNode ? null : node.node_id)}
                    className={`p-3 rounded-lg border cursor-pointer transition ${
                      selectedNode === node.node_id
                        ? "border-accent bg-panel"
                        : "border-border bg-panel/50 hover:border-gray-600"
                    }`}
                  >
                    <div className="flex justify-between items-center mb-1">
                      <span className="font-mono text-xs font-bold text-white">
                        {node.node_id}
                      </span>
                      <span
                        className={`text-[9px] font-mono px-2 py-0.5 rounded ${
                          node.status === "online"
                            ? "bg-statusGreen/15 text-statusGreen"
                            : "bg-statusDanger/15 text-statusDanger"
                        }`}
                      >
                        {node.status.toUpperCase()}
                      </span>
                    </div>
                    <div className="text-[10px] font-mono text-gray-500 mb-2">
                      {node.hostname} · {node.cpu_cores} cores · {node.ram_gb}GB
                    </div>
                    {/* CPU Bar */}
                    <div className="mb-1 text-[9px] font-mono flex justify-between text-gray-400">
                      <span>CPU</span>
                      <span>{node.cpu_pct.toFixed(0)}%</span>
                    </div>
                    <div className="w-full h-1 bg-border rounded-full overflow-hidden mb-2">
                      <div
                        className="h-full bg-accent transition-all"
                        style={{ width: `${Math.min(node.cpu_pct, 100)}%` }}
                      />
                    </div>
                    {/* RAM Bar */}
                    <div className="mb-1 text-[9px] font-mono flex justify-between text-gray-400">
                      <span>RAM</span>
                      <span>{node.ram_pct.toFixed(0)}%</span>
                    </div>
                    <div className="w-full h-1 bg-border rounded-full overflow-hidden">
                      <div
                        className="h-full bg-statusGreen transition-all"
                        style={{ width: `${Math.min(node.ram_pct, 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Stream Pool */}
          <div>
            <h2 className="text-[10px] font-mono tracking-widest text-accent uppercase pb-2 border-b border-border mb-3 flex items-center gap-2">
              <span className="w-1 h-3 bg-accent inline-block" /> Stream Pool
            </h2>
            <div className="space-y-2 mb-3">
              {Object.keys(pool).length === 0 ? (
                <p className="text-[10px] font-mono text-gray-500">No streams in pool.</p>
              ) : (
                Object.entries(pool).map(([url, assignedNode]) => (
                  <div
                    key={url}
                    className="flex items-center justify-between p-2 rounded bg-panel border border-border text-[10px] font-mono"
                  >
                    <div className="truncate pr-2">
                      <span className="text-accent">{url.split("/").pop() || url}</span>
                      <span className="text-gray-500 block text-[9px]">
                        {assignedNode ? `Assigned: ${assignedNode}` : "Unassigned"}
                      </span>
                    </div>
                    <button
                      onClick={() => handleRemoveStream(url)}
                      className="text-gray-500 hover:text-statusDanger p-1"
                      title="Remove stream"
                    >
                      ✕
                    </button>
                  </div>
                ))
              )}
            </div>

            {/* Add Stream Form */}
            <form onSubmit={handleAddStream} className="space-y-2">
              <input
                type="text"
                placeholder="rtsp://... or video path"
                value={newStreamUrl}
                onChange={(e) => setNewStreamUrl(e.target.value)}
                className="w-full bg-panel border border-border rounded px-3 py-1.5 text-xs font-mono text-gray-200 outline-none focus:border-accent"
              />
              <button
                type="submit"
                className="w-full border border-accent text-accent hover:bg-accent hover:text-black py-1.5 rounded text-xs font-mono transition tracking-wider"
              >
                + Add Stream
              </button>
            </form>
          </div>

          {/* Assign Stream Form */}
          <div>
            <h2 className="text-[10px] font-mono tracking-widest text-accent uppercase pb-2 border-b border-border mb-3 flex items-center gap-2">
              <span className="w-1 h-3 bg-accent inline-block" /> Assign Stream
            </h2>
            <form onSubmit={handleAssignStream} className="space-y-2">
              <select
                value={assignStreamUrl}
                onChange={(e) => setAssignStreamUrl(e.target.value)}
                className="w-full bg-panel border border-border rounded px-2 py-1.5 text-xs font-mono text-gray-200 outline-none"
              >
                <option value="">-- Select Stream --</option>
                {Object.keys(pool).map((u) => (
                  <option key={u} value={u}>
                    {u.split("/").pop() || u}
                  </option>
                ))}
              </select>
              <select
                value={assignNodeId}
                onChange={(e) => setAssignNodeId(e.target.value)}
                className="w-full bg-panel border border-border rounded px-2 py-1.5 text-xs font-mono text-gray-200 outline-none"
              >
                <option value="">-- Select Node --</option>
                {onlineNodes.map((n) => (
                  <option key={n.node_id} value={n.node_id}>
                    {n.node_id}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                className="w-full border border-accent text-accent hover:bg-accent hover:text-black py-1.5 rounded text-xs font-mono transition tracking-wider"
              >
                Assign →
              </button>
            </form>
          </div>
        </aside>

        {/* Center: Stat boxes, Video grid & Stats table */}
        <main className="flex-1 overflow-y-auto p-4 space-y-4">
          {/* Metrics Row */}
          <div className="grid grid-cols-4 gap-4">
            <div className="bg-panel border border-border p-4 rounded-lg relative overflow-hidden">
              <div className="text-[9px] font-mono text-gray-400 uppercase tracking-widest">
                Nodes Online
              </div>
              <div className="text-2xl font-bold font-mono text-accent mt-1">
                {onlineNodes.length}
              </div>
              <div className="absolute bottom-0 left-0 right-0 h-0.5 bg-gradient-to-r from-accent to-transparent" />
            </div>

            <div className="bg-panel border border-border p-4 rounded-lg relative overflow-hidden">
              <div className="text-[9px] font-mono text-gray-400 uppercase tracking-widest">
                Active Streams
              </div>
              <div className="text-2xl font-bold font-mono text-accent mt-1">
                {activeStreamsCount}
              </div>
              <div className="absolute bottom-0 left-0 right-0 h-0.5 bg-gradient-to-r from-accent to-transparent" />
            </div>

            <div className="bg-panel border border-border p-4 rounded-lg relative overflow-hidden">
              <div className="text-[9px] font-mono text-gray-400 uppercase tracking-widest">
                Average FPS
              </div>
              <div className="text-2xl font-bold font-mono text-statusGreen mt-1">
                {avgFps} <span className="text-xs text-gray-500">fps</span>
              </div>
              <div className="absolute bottom-0 left-0 right-0 h-0.5 bg-gradient-to-r from-statusGreen to-transparent" />
            </div>

            <div className="bg-panel border border-border p-4 rounded-lg relative overflow-hidden">
              <div className="text-[9px] font-mono text-gray-400 uppercase tracking-widest">
                Total Alerts
              </div>
              <div className="text-2xl font-bold font-mono text-statusWarn mt-1">
                {alerts.length}
              </div>
              <div className="absolute bottom-0 left-0 right-0 h-0.5 bg-gradient-to-r from-statusWarn to-transparent" />
            </div>
          </div>

          {/* Live Video Streams Grid */}
          <div className="bg-surface border border-border rounded-lg p-4">
            <div className="text-xs font-mono text-accent tracking-widest uppercase mb-3 flex items-center justify-between">
              <span>Live Video Feeds (MJPEG Streams)</span>
              <span className="text-[10px] text-gray-500">
                Direct annotated stream from edge inference
              </span>
            </div>

            {Object.keys(streamStats).length === 0 ? (
              <div className="h-48 border border-dashed border-border rounded flex items-center justify-center font-mono text-xs text-gray-500">
                No active video streams. Assign streams to an online edge node.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {Object.entries(streamStats).map(([key, s]) => {
                  const [nodeId, streamId] = key.split(":");
                  const mjpegUrl = cctvApi.getMjpegUrl(nodeId, streamId);
                  return (
                    <div
                      key={key}
                      className="bg-panel border border-border rounded-lg overflow-hidden group hover:border-accent transition"
                    >
                      <div className="flex justify-between items-center px-3 py-2 bg-black/40 text-[10px] font-mono">
                        <span className="text-accent truncate">
                          {s.stream_name || `Stream ${streamId}`}
                        </span>
                        <span className="text-statusGreen font-bold">{s.fps.toFixed(1)} FPS</span>
                      </div>
                      <div className="relative aspect-video bg-black flex items-center justify-center overflow-hidden">
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={mjpegUrl}
                          alt={`Stream ${s.stream_name}`}
                          className="w-full h-full object-cover"
                          onError={(e) => {
                            (e.target as HTMLElement).style.display = "none";
                          }}
                        />
                      </div>
                      <div className="flex justify-between items-center px-3 py-2 text-[9px] font-mono text-gray-400 bg-black/30">
                        <span>Model: {s.model_ms.toFixed(1)}ms</span>
                        <span>E2E: {s.e2e_ms.toFixed(1)}ms</span>
                        <span className="text-accent">{nodeId}</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Stream Statistics Table */}
          <div className="bg-surface border border-border rounded-lg overflow-hidden">
            <div className="px-4 py-3 border-b border-border text-xs font-mono text-accent uppercase tracking-wider flex justify-between items-center">
              <span>Stream Performance Telemetry</span>
              <span className="text-[10px] text-gray-500">Auto-refreshed via WebSockets</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left font-mono text-xs">
                <thead className="bg-panel text-gray-400 border-b border-border text-[10px]">
                  <tr>
                    <th className="py-2.5 px-4">STREAM</th>
                    <th className="py-2.5 px-4">NODE</th>
                    <th className="py-2.5 px-4">FPS</th>
                    <th className="py-2.5 px-4">MODEL LATENCY</th>
                    <th className="py-2.5 px-4">E2E LATENCY</th>
                    <th className="py-2.5 px-4">STATUS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {Object.keys(streamStats).length === 0 ? (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-gray-500 text-xs">
                        No telemetry data available.
                      </td>
                    </tr>
                  ) : (
                    Object.entries(streamStats).map(([key, s]) => {
                      const [nodeId] = key.split(":");
                      const isLive = s.fps > 0;
                      return (
                        <tr key={key} className="hover:bg-panel/40 transition">
                          <td className="py-2.5 px-4 text-accent font-medium">
                            {s.stream_name}
                          </td>
                          <td className="py-2.5 px-4">{nodeId}</td>
                          <td className="py-2.5 px-4 text-statusGreen font-semibold">
                            {s.fps.toFixed(1)}
                          </td>
                          <td className="py-2.5 px-4">{s.model_ms.toFixed(1)} ms</td>
                          <td className="py-2.5 px-4">{s.e2e_ms.toFixed(1)} ms</td>
                          <td className="py-2.5 px-4">
                            <span
                              className={`text-[9px] px-2 py-0.5 rounded font-bold ${
                                isLive
                                  ? "bg-statusGreen/15 text-statusGreen"
                                  : "bg-statusDanger/15 text-statusDanger"
                              }`}
                            >
                              {isLive ? "LIVE" : "OFFLINE"}
                            </span>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </main>

        {/* Right Panel: Alerts & HAR Activity Log */}
        <aside className="w-80 bg-surface border-l border-border flex flex-col shrink-0 overflow-hidden">
          <div className="p-3 border-b border-border flex items-center justify-between">
            <h2 className="text-xs font-mono text-accent uppercase tracking-wider flex items-center gap-2">
              <span className="w-1.5 h-1.5 rounded-full bg-statusWarn" /> Live Alerts
            </h2>
            <button
              onClick={handleClearAlerts}
              className="text-[10px] font-mono text-gray-400 hover:text-statusDanger border border-border px-2 py-0.5 rounded transition"
            >
              Clear
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            {alerts.length === 0 ? (
              <p className="text-xs font-mono text-gray-500 text-center py-10">
                No alerts detected.
              </p>
            ) : (
              alerts.slice(0, 50).map((alert, idx) => {
                const borderClass =
                  alert.level === "critical"
                    ? "border-l-statusDanger text-statusDanger"
                    : alert.level === "warning"
                    ? "border-l-statusWarn text-statusWarn"
                    : "border-l-accent text-accent";

                return (
                  <div
                    key={idx}
                    className={`bg-panel p-2.5 rounded border border-border border-l-4 text-xs font-mono ${borderClass}`}
                  >
                    <div className="flex justify-between items-start mb-1">
                      <span className="font-semibold">{alert.title}</span>
                      <span className="text-[9px] text-gray-500">{alert.time}</span>
                    </div>
                    <p className="text-[10px] text-gray-300 mb-1">{alert.message}</p>
                    {alert.suggestion && (
                      <div className="text-[9px] text-accent bg-accent/5 p-1 rounded">
                        💡 {alert.suggestion}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
