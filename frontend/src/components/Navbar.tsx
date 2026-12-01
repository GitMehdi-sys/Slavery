'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Radio, ShieldCheck, LogOut, User } from 'lucide-react';
import { useAuth } from '@/lib/auth-context';

export function Navbar() {
  const pathname = usePathname();
  const { user, isLoggedIn, isSuperAdmin, logout } = useAuth();
  const [busy, setBusy] = useState(false);

  const linkClass = (href: string) =>
    `px-3 py-1.5 rounded-lg font-mono text-xs transition ${
      pathname === href
        ? 'bg-[#00d4ff]/15 text-[#00d4ff] border border-[#00d4ff]/40'
        : 'text-slate-400 hover:text-slate-100 hover:bg-[#111820]'
    }`;

  return (
    <header className="sticky top-0 z-30 border-b border-[#1e2d3d] bg-[#0d1117]/95 backdrop-blur">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 h-14 flex items-center justify-between gap-4">
        <div className="flex items-center gap-6">
          <Link href="/" className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg border border-[#00d4ff]/60 bg-[#00d4ff]/10 flex items-center justify-center">
              <Radio className="w-4 h-4 text-[#00d4ff]" />
            </div>
            <div>
              <div className="font-mono text-xs font-black tracking-widest text-[#00d4ff]">
                SLAVERY GRID
              </div>
              <div className="text-[9px] font-mono text-slate-500">KARMA SURVEILLANCE</div>
            </div>
          </Link>

          <nav className="hidden sm:flex items-center gap-1">
            <Link href="/" className={linkClass('/')}>
              Leaderboard
            </Link>
            <Link href="/rules" className={linkClass('/rules')}>
              Rules
            </Link>
            {isLoggedIn && (
              <Link href="/profile" className={linkClass('/profile')}>
                My Portal
              </Link>
            )}
            {isSuperAdmin && (
              <Link
                href="/admin/dashboard"
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg font-mono text-xs text-amber-300 border border-amber-400/30 bg-amber-500/10 hover:bg-amber-500/20 transition"
              >
                <ShieldCheck className="w-3.5 h-3.5" /> Admin Cockpit
              </Link>
            )}
          </nav>
        </div>

        <div className="flex items-center gap-2">
          {isLoggedIn && user ? (
            <>
              <Link
                href="/profile"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#1e2d3d] bg-[#111820] font-mono text-xs text-slate-200 hover:border-[#00d4ff]/40"
              >
                <User className="w-3.5 h-3.5 text-[#00d4ff]" />
                <span>{user.gamertag}</span>
                <span className="text-[#00ff88] font-bold">({user.total_karma})</span>
              </Link>
              <button
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  await logout();
                  setBusy(false);
                }}
                className="p-2 rounded-lg border border-[#1e2d3d] text-slate-400 hover:text-[#ff3355] hover:border-[#ff3355]/40 transition"
                title="Sign out"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </>
          ) : (
            <>
              <Link
                href="/login"
                className="px-3 py-1.5 rounded-lg font-mono text-xs text-slate-300 hover:text-white"
              >
                Login
              </Link>
              <Link
                href="/register"
                className="px-3 py-1.5 rounded-lg bg-[#00d4ff] text-[#080c10] font-mono text-xs font-bold hover:bg-[#33ddff] transition"
              >
                Join Grid
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
