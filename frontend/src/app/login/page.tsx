'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Lock, Mail, KeyRound } from 'lucide-react';
import { Navbar } from '@/components/Navbar';
import { useAuth } from '@/lib/auth-context';

export default function LoginPage() {
  const router = useRouter();
  const { login } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [totpCode, setTotpCode] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user = await login(email, password, totpCode);
      router.push(user.is_superadmin ? '/admin/dashboard' : '/profile');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#080c10] text-slate-200 flex flex-col">
      <Navbar />
      <main className="flex-1 flex items-center justify-center px-4 py-12 relative z-10">
        <div className="w-full max-w-md rounded-xl border border-[#1e2d3d] bg-[#111820] p-6 space-y-5">
          <div>
            <div className="text-[10px] font-mono tracking-widest text-[#00d4ff] uppercase">
              Identity Access Portal
            </div>
            <h1 className="text-xl font-mono font-black text-white mt-1">SIGN IN TO SLAVERY</h1>
          </div>

          {error && (
            <div className="rounded-lg border border-[#ff3355]/50 bg-[#ff3355]/10 px-3 py-2 text-xs font-mono text-[#ff3355]">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-[11px] font-mono text-slate-400 mb-1">EMAIL OR USERNAME</label>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                <input
                  type="text"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded-lg pl-9 pr-3 py-2 text-sm font-mono text-slate-100 focus:outline-none focus:border-[#00d4ff]"
                  placeholder="citizen@example.com"
                />
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-mono text-slate-400 mb-1">PASSWORD</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded-lg pl-9 pr-3 py-2 text-sm font-mono text-slate-100 focus:outline-none focus:border-[#00d4ff]"
                  placeholder="••••••••"
                />
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-mono text-slate-500 mb-1">
                2FA TOTP CODE (SuperAdmin with 2FA only)
              </label>
              <div className="relative">
                <KeyRound className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                <input
                  type="text"
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value)}
                  className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded-lg pl-9 pr-3 py-2 text-sm font-mono text-slate-100 focus:outline-none focus:border-[#00d4ff]"
                  placeholder="Optional 6-digit code"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 rounded-lg bg-[#00d4ff] text-[#080c10] font-mono text-xs font-black tracking-wider hover:bg-[#33ddff] disabled:opacity-50 transition"
            >
              {submitting ? 'AUTHENTICATING...' : 'AUTHENTICATE'}
            </button>
          </form>

          <div className="pt-2 border-t border-[#1e2d3d] text-center text-xs font-mono text-slate-400">
            New citizen?{' '}
            <Link href="/register" className="text-[#00d4ff] hover:underline">
              Create account & claim history
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
