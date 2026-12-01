'use client';

import React, { useEffect, useState } from 'react';
import { Scale, Clock, Repeat } from 'lucide-react';
import { Navbar } from '@/components/Navbar';
import { KarmaDelta } from '@/components/KarmaDelta';
import { karmaApi } from '@/lib/api';
import type { ScoringRule } from '@/lib/types';

export default function RulesPage() {
  const [rules, setRules] = useState<ScoringRule[]>([]);
  const [loading, setLoading] = useState(true);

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
            <span>Public Code of Conduct</span>
          </div>
          <h1 className="text-2xl font-mono font-black text-white mt-1">
            AUTOMATED KARMA SCORING RULES
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            All edge CCTV cameras evaluate these active rules in real time with cooldown and daily-cap fairness guards.
          </p>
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
