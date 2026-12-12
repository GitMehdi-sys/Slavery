'use client';

import React, { useEffect, useState, useCallback } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import {
  LayoutDashboard,
  Scale,
  Zap,
  UserSearch,
  Bell,
  Video,
  History,
  Menu,
  X,
  AlertTriangle,
  Radio,
  ArrowLeft,
  ClipboardCheck,
  Settings2,
  ScanLine,
} from 'lucide-react';
import { useAuth } from '@/lib/auth-context';
import { useAdminCockpitWS } from '@/lib/websocket';
import { cctvApi } from '@/lib/api';
import type { WSMessage } from '@/lib/types';

const NAV_ITEMS = [
  { label: 'Dashboard',  href: '/admin/dashboard',  icon: LayoutDashboard },
  { label: 'Rules',      href: '/admin/rules',      icon: Scale },
  { label: 'Karma',      href: '/admin/karma',      icon: Zap },
  { label: 'Review Queue', href: '/admin/review',    icon: ClipboardCheck },
  { label: 'Site Policies', href: '/admin/policies', icon: Settings2 },
  { label: 'Identities', href: '/admin/identities', icon: UserSearch },
  { label: 'Alerts',     href: '/admin/alerts',     icon: Bell },
  { label: 'Streams',    href: '/admin/streams',    icon: Video },
  { label: 'Test Detection', href: '/admin/test-detection', icon: ScanLine },
  { label: 'Audit Log',  href: '/admin/audit',      icon: History },
];

export function AdminShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, isLoggedIn, isSuperAdmin } = useAuth();
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [anomalyBanner, setAnomalyBanner] = useState<string | null>(null);
  const [nodesOnline, setNodesOnline] = useState(0);
  const [activeStreams, setActiveStreams] = useState(0);

  useEffect(() => {
    if (!loading && (!isLoggedIn || !isSuperAdmin)) {
      router.replace(isLoggedIn ? '/' : '/login');
    }
  }, [loading, isLoggedIn, isSuperAdmin, router]);

  const handleWsMsg = useCallback((msg: WSMessage) => {
    if (msg.event === 'ANOMALY_FLAG') {
      const payload = msg.data as { message?: string };
      setAnomalyBanner(payload?.message || 'Anomaly detected on edge scoring stream!');
    }
  }, []);

  const { isConnected } = useAdminCockpitWS(isSuperAdmin, handleWsMsg);

  useEffect(() => {
    if (!isSuperAdmin) return;
    const load = async () => {
      try {
        const s = await cctvApi.getStats();
        setNodesOnline(s.nodes.filter((n) => n.status === 'online').length);
        setActiveStreams(Object.values(s.stream_pool).filter(Boolean).length);
      } catch {
        // ignore
      }
    };
    load();
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, [isSuperAdmin]);

  if (loading || !isSuperAdmin) {
    return (
      <div className="min-h-screen bg-[#080c10] flex items-center justify-center font-mono text-xs text-slate-400">
        VERIFYING SUPERADMIN CLEARANCE...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#080c10] text-slate-200 flex">
      {/* Sidebar */}
      <aside
        className={`${
          sidebarOpen ? 'w-60' : 'w-16'
        } border-r border-[#1e2d3d] bg-[#0d1117] flex flex-col transition-all duration-200 shrink-0`}
      >
        <div className="h-14 px-3 border-b border-[#1e2d3d] flex items-center justify-between">
          {sidebarOpen && (
            <div className="flex items-center gap-2">
              <Radio className="w-4 h-4 text-[#00d4ff]" />
              <span className="font-mono text-xs font-bold tracking-widest text-[#00d4ff]">
                OVERLORD COCKPIT
              </span>
            </div>
          )}
          <button
            onClick={() => setSidebarOpen((v) => !v)}
            className="p-1.5 rounded hover:bg-[#111820] text-slate-400"
            aria-label="Toggle sidebar"
          >
            {sidebarOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>
        </div>

        <nav className="flex-1 p-2 space-y-1">
          {NAV_ITEMS.map(({ label, href, icon: Icon }) => {
            const active = pathname === href || pathname.startsWith(href + '/');
            return (
              <Link
                key={href}
                href={href}
                className={`flex items-center gap-3 px-3 py-2.5 rounded-lg font-mono text-xs transition ${
                  active
                    ? 'bg-[#00d4ff]/15 text-[#00d4ff] border border-[#00d4ff]/40'
                    : 'text-slate-400 hover:bg-[#111820] hover:text-slate-100'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                {sidebarOpen && <span>{label}</span>}
              </Link>
            );
          })}
        </nav>

        <div className="p-3 border-t border-[#1e2d3d]">
          <Link
            href="/"
            className="flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-mono text-slate-400 hover:text-[#00d4ff] hover:bg-[#111820]"
          >
            <ArrowLeft className="w-4 h-4 shrink-0" />
            {sidebarOpen && <span>Public Board</span>}
          </Link>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Live Status Bar */}
        <header className="h-14 border-b border-[#1e2d3d] bg-[#0d1117]/95 px-6 flex items-center justify-between">
          <div className="flex items-center gap-4 text-xs font-mono">
            <span className="inline-flex items-center gap-1.5 text-slate-300">
              <span className={`w-2 h-2 rounded-full ${isConnected ? 'bg-[#00ff88]' : 'bg-amber-400'}`} />
              WS: {isConnected ? 'CONNECTED' : 'SYNCING'}
            </span>
            <span className="text-slate-500">|</span>
            <span className="text-[#00ff88]">{nodesOnline} NODES ONLINE</span>
            <span className="text-slate-500">|</span>
            <span className="text-[#00d4ff]">{activeStreams} ACTIVE STREAMS</span>
          </div>
          <div className="text-xs font-mono text-slate-400">
            ADMIN: <span className="text-amber-300 font-bold">{user?.gamertag}</span>
          </div>
        </header>

        {anomalyBanner && (
          <div className="bg-[#ff3355]/15 border-b border-[#ff3355]/50 px-6 py-2.5 flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs font-mono text-[#ff3355]">
              <AlertTriangle className="w-4 h-4" />
              <span>{anomalyBanner}</span>
            </div>
            <button
              onClick={() => setAnomalyBanner(null)}
              className="text-xs font-mono text-slate-300 hover:text-white"
            >
              DISMISS
            </button>
          </div>
        )}

        <main className="flex-1 p-6 overflow-y-auto relative z-10">{children}</main>
      </div>
    </div>
  );
}
