'use client';

import React, { useEffect, useState } from 'react';
import { History, Search } from 'lucide-react';
import { adminApi } from '@/lib/api';
import type { AuditEntry } from '@/lib/types';

export default function AuditLogsPage() {
  const [logs, setLogs] = useState<AuditEntry[]>([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [actionType, setActionType] = useState('');
  const [search, setSearch] = useState('');

  useEffect(() => {
    adminApi
      .getAuditLogs(page, actionType, search)
      .then((res) => {
        setLogs(res.results || []);
        setCount(res.count || 0);
      })
      .catch(() => {});
  }, [page, actionType, search]);

  return (
    <div className="space-y-6">
      <div>
        <div className="flex items-center gap-2 text-[#00d4ff] font-mono text-xs uppercase tracking-widest">
          <History className="w-4 h-4" />
          <span>Append-Only Accountability Ledger</span>
        </div>
        <h1 className="text-xl font-mono font-black text-white mt-1">SUPERADMIN AUDIT LOGS</h1>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-3 font-mono text-xs">
        <select
          value={actionType}
          onChange={(e) => {
            setPage(1);
            setActionType(e.target.value);
          }}
          className="bg-[#111820] border border-[#1e2d3d] rounded-lg px-3 py-2 text-slate-200"
        >
          <option value="">All Action Types</option>
          <option value="KARMA_OVERRIDE">KARMA_OVERRIDE</option>
          <option value="RULE_CREATE">RULE_CREATE</option>
          <option value="RULE_EDIT">RULE_EDIT</option>
          <option value="RULE_DELETE">RULE_DELETE</option>
          <option value="ALERT_BROADCAST">ALERT_BROADCAST</option>
          <option value="IDENTITY_MERGE">IDENTITY_MERGE</option>
          <option value="IDENTITY_DELETE">IDENTITY_DELETE</option>
        </select>

        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setPage(1);
              setSearch(e.target.value);
            }}
            placeholder="Search target or reason..."
            className="w-full bg-[#111820] border border-[#1e2d3d] rounded-lg pl-9 pr-3 py-2 text-slate-200"
          />
        </div>
      </div>

      {/* Read-only Table */}
      <div className="rounded-xl border border-[#1e2d3d] bg-[#111820] overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs font-mono">
            <thead className="border-b border-[#1e2d3d] bg-[#0d1117] text-[10px] text-slate-400 uppercase">
              <tr>
                <th className="py-3 px-4">Timestamp</th>
                <th className="py-3 px-4">Admin</th>
                <th className="py-3 px-4">Action</th>
                <th className="py-3 px-4">Target</th>
                <th className="py-3 px-4">Reason</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1e2d3d]/60">
              {logs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-8 text-center text-slate-500">
                    No audit records found.
                  </td>
                </tr>
              ) : (
                logs.map((l) => (
                  <tr key={l.id} className="hover:bg-[#16202b]">
                    <td className="py-3 px-4 text-slate-400 whitespace-nowrap">
                      {new Date(l.createdAt).toLocaleString()}
                    </td>
                    <td className="py-3 px-4 text-amber-300 font-bold">{l.admin}</td>
                    <td className="py-3 px-4 text-[#00d4ff]">{l.actionType}</td>
                    <td className="py-3 px-4 text-white">{l.targetDescription}</td>
                    <td className="py-3 px-4 text-slate-300">{l.reason}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Pagination */}
      <div className="flex items-center justify-between font-mono text-xs text-slate-400">
        <span>Total immutable entries: {count}</span>
        <div className="flex gap-2">
          <button
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="px-3 py-1.5 rounded border border-[#1e2d3d] disabled:opacity-40"
          >
            Prev
          </button>
          <span className="px-3 py-1.5">Page {page}</span>
          <button
            disabled={logs.length < 50}
            onClick={() => setPage((p) => p + 1)}
            className="px-3 py-1.5 rounded border border-[#1e2d3d] disabled:opacity-40"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
