'use client';

import React, { useEffect, useState } from 'react';
import { Plus, Pencil, Trash2, X } from 'lucide-react';
import { adminApi } from '@/lib/api';
import { KarmaDelta } from '@/components/KarmaDelta';
import type { ScoringRule } from '@/lib/types';

export default function RulesManagerPage() {
  const [rules, setRules] = useState<ScoringRule[]>([]);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<ScoringRule | null>(null);
  const [form, setForm] = useState({
    actionKey: '',
    label: '',
    pointDelta: 5,
    descriptionTemplate: 'Detected action ({delta})',
    cooldownSeconds: 60,
    dailyCap: 5,
    isActive: true,
  });
  const [error, setError] = useState<string | null>(null);

  const loadRules = () => {
    adminApi.getRules().then(setRules).catch(() => {});
  };

  useEffect(() => {
    loadRules();
  }, []);

  const openCreate = () => {
    setEditing(null);
    setForm({
      actionKey: '',
      label: '',
      pointDelta: 5,
      descriptionTemplate: 'Detected action ({delta})',
      cooldownSeconds: 60,
      dailyCap: 5,
      isActive: true,
    });
    setError(null);
    setModalOpen(true);
  };

  const openEdit = (r: ScoringRule) => {
    setEditing(r);
    setForm({
      actionKey: r.actionKey,
      label: r.label,
      pointDelta: r.pointDelta,
      descriptionTemplate: r.descriptionTemplate,
      cooldownSeconds: r.cooldownSeconds,
      dailyCap: r.dailyCap,
      isActive: r.isActive,
    });
    setError(null);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!form.descriptionTemplate.includes('{delta}')) {
      setError('descriptionTemplate must contain {delta}');
      return;
    }
    try {
      if (editing) {
        await adminApi.updateRule(editing.id, form);
      } else {
        await adminApi.createRule(form);
      }
      setModalOpen(false);
      loadRules();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Save failed');
    }
  };

  const handleToggle = async (r: ScoringRule) => {
    await adminApi.updateRule(r.id, { isActive: !r.isActive });
    loadRules();
  };

  const handleDelete = async (r: ScoringRule) => {
    if (!confirm(`Delete or deactivate rule "${r.actionKey}"?`)) return;
    await adminApi.deleteRule(r.id);
    loadRules();
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-mono font-black text-white">SCORING RULES ENGINE</h1>
          <p className="text-xs text-slate-400">
            Configure action-to-karma deltas, cooldowns, and daily caps in real time.
          </p>
        </div>
        <button
          onClick={openCreate}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#00d4ff] text-[#080c10] font-mono text-xs font-black hover:bg-[#33ddff]"
        >
          <Plus className="w-4 h-4" /> NEW RULE
        </button>
      </div>

      <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs font-mono">
            <thead className="border-b border-[#1e2d3d] bg-[#0d1117] text-[10px] text-slate-400 uppercase">
              <tr>
                <th className="py-3 px-4">Action Key</th>
                <th className="py-3 px-4">Label</th>
                <th className="py-3 px-4">Delta</th>
                <th className="py-3 px-4">Cooldown</th>
                <th className="py-3 px-4">Daily Cap</th>
                <th className="py-3 px-4">Active</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1e2d3d]/60">
              {rules.map((r) => (
                <tr key={r.id} className="hover:bg-[#16202b]">
                  <td className="py-3 px-4 text-[#00d4ff] font-bold">{r.actionKey}</td>
                  <td className="py-3 px-4 text-slate-200">{r.label}</td>
                  <td className="py-3 px-4">
                    <KarmaDelta delta={r.pointDelta} />
                  </td>
                  <td className="py-3 px-4 text-slate-400">{r.cooldownSeconds}s</td>
                  <td className="py-3 px-4 text-slate-400">{r.dailyCap}/day</td>
                  <td className="py-3 px-4">
                    <button
                      onClick={() => handleToggle(r)}
                      className={`px-2 py-0.5 rounded text-[10px] font-bold border ${
                        r.isActive
                          ? 'bg-[#00ff88]/15 text-[#00ff88] border-[#00ff88]/40'
                          : 'bg-slate-800 text-slate-500 border-slate-700'
                      }`}
                    >
                      {r.isActive ? 'ACTIVE' : 'DISABLED'}
                    </button>
                  </td>
                  <td className="py-3 px-4 text-right space-x-2">
                    <button
                      onClick={() => openEdit(r)}
                      className="text-slate-400 hover:text-[#00d4ff]"
                      title="Edit"
                    >
                      <Pencil className="w-4 h-4 inline" />
                    </button>
                    <button
                      onClick={() => handleDelete(r)}
                      className="text-slate-400 hover:text-[#ff3355]"
                      title="Delete"
                    >
                      <Trash2 className="w-4 h-4 inline" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Rule Editor Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="w-full max-w-lg rounded-xl border border-[#1e2d3d] bg-[#111820] p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="font-mono text-sm font-black text-white">
                {editing ? `EDIT RULE: ${editing.actionKey}` : 'CREATE SCORING RULE'}
              </h2>
              <button onClick={() => setModalOpen(false)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>

            {error && (
              <div className="rounded border border-[#ff3355]/50 bg-[#ff3355]/10 px-3 py-2 text-xs font-mono text-[#ff3355]">
                {error}
              </div>
            )}

            <form onSubmit={handleSave} className="space-y-3 font-mono text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">ACTION KEY</label>
                  <input
                    required
                    value={form.actionKey}
                    onChange={(e) => setForm({ ...form, actionKey: e.target.value })}
                    className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
                    placeholder="holding_door"
                  />
                </div>
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">POINT DELTA</label>
                  <input
                    type="number"
                    required
                    value={form.pointDelta}
                    onChange={(e) => setForm({ ...form, pointDelta: Number(e.target.value) })}
                    className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[10px] text-slate-400 mb-1">LABEL</label>
                <input
                  required
                  value={form.label}
                  onChange={(e) => setForm({ ...form, label: e.target.value })}
                  className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
                  placeholder="Holding Door Open"
                />
              </div>

              <div>
                <label className="block text-[10px] text-slate-400 mb-1">
                  DESCRIPTION TEMPLATE (must include {'{delta}'})
                </label>
                <input
                  required
                  value={form.descriptionTemplate}
                  onChange={(e) => setForm({ ...form, descriptionTemplate: e.target.value })}
                  className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">COOLDOWN (SEC)</label>
                  <input
                    type="number"
                    min={0}
                    required
                    value={form.cooldownSeconds}
                    onChange={(e) =>
                      setForm({ ...form, cooldownSeconds: Number(e.target.value) })
                    }
                    className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">DAILY CAP</label>
                  <input
                    type="number"
                    min={1}
                    required
                    value={form.dailyCap}
                    onChange={(e) => setForm({ ...form, dailyCap: Number(e.target.value) })}
                    className="w-full bg-[#0d1117] border border-[#1e2d3d] rounded px-3 py-2 text-slate-100"
                  />
                </div>
              </div>

              <div className="pt-2 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="px-4 py-2 rounded border border-[#1e2d3d] text-slate-400 hover:text-white"
                >
                  CANCEL
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 rounded bg-[#00d4ff] text-[#080c10] font-black"
                >
                  SAVE RULE
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
