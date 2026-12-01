'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { UserPlus } from 'lucide-react';
import { Navbar } from '@/components/Navbar';
import { useAuth } from '@/lib/auth-context';

export default function RegisterPage() {
  const router = useRouter();
  const { register } = useAuth();
  const [email, setEmail] = useState('');
  const [gamertag, setGamertag] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await register(email, password, gamertag);
      router.push('/profile');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#080c10] text-slate-200 flex flex-col">
      <Navbar />
      <main className="flex-1 flex items-center justify-center px-4 py-12 relative z-10">
        <div className="w-full max-w-md rounded-xl border border-[#1e2d3d] bg-[#111820] p-6 space-y-5">
          <div className="flex items-center gap-2 text-[#00ff88] font-mono text-xs uppercase tracking-widest">
            <UserPlus className="w-4 h-4" />
            <span>Citizen Onboarding</span>
          </div>
          <h1 className="text-xl font-mono font-black text-white">CREATE CITIZEN ACCOUNT</h1>

          {error && (
            <div className="rounded-lg border border-[#ff3355]/50 bg-[#ff3355]/10 px-3 py-2 text-xs font-mono text-[#ff3355]">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-[11px] font-mono text-slate-400 mb-1">GAMERTAG</label>
              <input
                type="text"
                required
                value={gamertag}
                onChange={(e) => setGamertag(e.target.value)}
                className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded-lg px-3 py-2 text-sm font-mono text-slate-100 focus:outline-none focus:border-[#00d4ff]"
                placeholder="CyberSamurai"
              />
            </div>
            <div>
              <label className="block text-[11px] font-mono text-slate-400 mb-1">EMAIL</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded-lg px-3 py-2 text-sm font-mono text-slate-100 focus:outline-none focus:border-[#00d4ff]"
                placeholder="citizen@example.com"
              />
            </div>
            <div>
              <label className="block text-[11px] font-mono text-slate-400 mb-1">PASSWORD</label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded-lg px-3 py-2 text-sm font-mono text-slate-100 focus:outline-none focus:border-[#00d4ff]"
                placeholder="Minimum 8 strong characters"
              />
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 rounded-lg bg-[#00ff88] text-[#080c10] font-mono text-xs font-black tracking-wider hover:bg-[#33ffa0] disabled:opacity-50 transition"
            >
              {submitting ? 'CREATING ACCOUNT...' : 'REGISTER CITIZEN'}
            </button>
          </form>

          <div className="pt-2 border-t border-[#1e2d3d] text-center text-xs font-mono text-slate-400">
            Already registered?{' '}
            <Link href="/login" className="text-[#00d4ff] hover:underline">
              Sign In
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
