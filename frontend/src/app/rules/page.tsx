'use client';

import React, { useEffect, useState } from 'react';
import { Scale, Clock, Repeat, ShieldCheck } from 'lucide-react';
import { Navbar } from '@/components/Navbar';
import { KarmaDelta } from '@/components/KarmaDelta';
import { karmaApi } from '@/lib/api';
import type { ScoringRule } from '@/lib/types';

export default function RulesPage() {
  const [rules, setRules] = useState<ScoringRule[]>([]);
  const [loading, setLoading] = useState(true);

  const playerRules = [
    { title: 'Play fairly', detail: 'Do not fake check-ins, tamper with cameras, or exploit scoring to gain points.' },
    { title: 'Respect people and property', detail: 'No harassment, threats, fighting, stealing, or damaging another player’s belongings or game equipment.' },
    { title: 'Leave shared spaces clean', detail: 'Put rubbish in the proper bins and leave shared areas ready for the next players.' },
    { title: 'Keep to the schedule', detail: 'Arrive for scheduled game activities. Punctuality uses the published schedule and a check-in event, never a camera estimate.' },
    { title: 'Keep shared routes safe', detail: 'Follow posted safety instructions and keep exits and accessible routes clear.' },
    { title: 'Help when you can', detail: 'Cooperate, assist other players, and treat shared property with care.' },
  ];

  useEffect(() => {
    karmaApi
      .getPublicRules()
      .then(setRules)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="min-h-screen bg-[#080c10] text-slate-200 flex flex-col">
      <Navbar />
      <main className="max-w-5xl w-full mx-auto px-4 sm:px-6 py-8 relative z-10 space-y-6">
        <div className="border border-[#1e2d3d] bg-[#111820] rounded-xl p-6">
          <div className="flex items-center gap-2 text-[#00d4ff] font-mono text-xs uppercase tracking-widest">
            <Scale className="w-4 h-4" />
            <span>Player Rules</span>
          </div>
          <h1 className="text-2xl font-mono font-black text-white mt-1">
            GAME RULEBOOK
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            In-game expectations for fair play, shared spaces, and scoring. Karma is a game score; it must not determine anyone’s real-world rights, work, or access to services.
          </p>
          <ul className="mt-4 grid gap-2 text-sm text-slate-300 sm:grid-cols-2">
            {playerRules.map((rule, index) => (
              <li key={rule.title} className="rounded-lg border border-[#1e2d3d] bg-[#0b1117] px-4 py-3">
                <span className="font-mono text-[10px] text-[#00d4ff]">RULE {String(index + 1).padStart(2, '0')}</span>
                <h2 className="mt-1 text-sm font-bold text-white">{rule.title}</h2>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">{rule.detail}</p>
              </li>
            ))}
          </ul>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <div className="flex gap-2 rounded-lg border border-[#1e2d3d] bg-[#0b1117] p-3 text-xs text-slate-400">
              <Clock className="mt-0.5 h-4 w-4 shrink-0 text-[#00d4ff]" />
              <p><strong className="text-slate-200">How scoring works:</strong> positive actions and schedule check-ins can earn game points. Punctuality comes from attendance records joined to a schedule, not video.</p>
            </div>
            <div className="flex gap-2 rounded-lg border border-[#1e2d3d] bg-[#0b1117] p-3 text-xs text-slate-400">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <p><strong className="text-slate-200">Review and appeal:</strong> disputed or negative event scores need moderator review. Players can appeal a decision; camera predictions alone are not proof.</p>
            </div>
          </div>
          <h2 className="text-sm font-mono font-bold text-white uppercase tracking-wider mt-6">
            Active in-game scoring rules
          </h2>
        </div>

        {loading ? (
          <div className="text-center py-12 font-mono text-xs text-slate-400">
            LOADING RULES...
          </div>
        ) : rules.length === 0 ? (
          <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-8 text-center font-mono text-xs text-slate-500">
            No active scoring rules configured yet.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {rules.map((rule) => (
              <div
                key={rule.id}
                className="rounded-xl border border-[#1e2d3d] bg-[#111820] p-5 flex flex-col justify-between gap-4 hover:border-[#00d4ff]/40 transition"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <span className="text-[10px] font-mono uppercase tracking-wider text-slate-500">
                        {rule.actionKey}
                      </span>
                      <h2 className="text-base font-mono font-bold text-white mt-0.5">
                        {rule.label}
                      </h2>
                    </div>
                    <KarmaDelta delta={rule.pointDelta} className="text-sm px-2.5 py-1" />
                  </div>
                  <p className="text-xs text-slate-400 mt-3 leading-relaxed">
                    {rule.descriptionTemplate}
                  </p>
                </div>

                <div className="flex items-center gap-4 pt-3 border-t border-[#1e2d3d] text-[11px] font-mono text-slate-400">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="w-3.5 h-3.5 text-[#00d4ff]" />
                    Cooldown: {rule.cooldownSeconds}s
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Repeat className="w-3.5 h-3.5 text-[#00ff88]" />
                    Daily Cap: {rule.dailyCap}/day
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
