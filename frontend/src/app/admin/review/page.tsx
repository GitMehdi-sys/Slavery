'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { API_BASE, reviewApi } from '@/lib/api';
import type { ConductAppeal, ConductReviewEvent, PaginatedResult } from '@/lib/types';

const temporalActions = new Set(['cleaning', 'littering', 'fighting', 'helping', 'holding_door', 'removing_item']);

function approvalEvidenceReady(event: ConductReviewEvent) {
  if (!event.evidence_available) return false;
  if (!temporalActions.has(event.action)) return true;
  return Boolean(event.evidence_media_type?.startsWith('video/') && event.event_start && event.event_end && event.track_id >= 0 && (event.action !== 'removing_item' || event.object_tracks.length > 0));
}

function evidenceUrl(path: string | null) {
  if (!path) return null;
  return /^https?:\/\//i.test(path) ? path : `${API_BASE}${path}`;
}

function EvidenceViewer({ event }: { event: ConductReviewEvent }) {
  const src = evidenceUrl(event.evidence_url);
  if (!src || !event.evidence_available) {
    return <div className="flex min-h-56 items-center justify-center rounded-lg border border-dashed border-amber-700 bg-black/40 px-4 text-center text-sm text-amber-300">Evidence is missing or unavailable. Approval is blocked; reject this unsupported proposal or obtain evidence before approving.</div>;
  }
  if (event.evidence_media_type?.startsWith('video/')) {
    return <video className="max-h-[34rem] w-full rounded-lg bg-black object-contain" controls playsInline preload="metadata" src={src}>Video playback is not supported by this browser.</video>;
  }
  return <img className="max-h-[34rem] w-full rounded-lg bg-black object-contain" src={src} alt={`Private evidence for event ${event.event_id}`} />;
}

function EventDetails({ event }: { event: ConductReviewEvent }) {
  return (
    <div className="grid gap-3 text-sm sm:grid-cols-2">
      <div><span className="text-slate-500">Finding</span><div className="font-semibold text-white">{event.action} · {Math.round(event.confidence * 100)}% confidence</div></div>
      <div><span className="text-slate-500">Identity</span><div className="font-semibold text-white">{event.resolved_identity || 'Unresolved'}</div></div>
      <div><span className="text-slate-500">Camera</span><div className="font-mono text-white">{event.node_id} · stream {event.stream_id}</div></div>
      <div><span className="text-slate-500">Time window</span><div className="text-white">{event.event_start ? new Date(event.event_start).toLocaleString() : new Date(event.timestamp).toLocaleString()} {event.event_end ? `— ${new Date(event.event_end).toLocaleString()}` : '(single-frame timestamp)'}</div></div>
      <div><span className="text-slate-500">Person track</span><div className="font-mono text-white">{event.track_id < 0 ? 'Not supplied' : event.track_id}</div></div>
      <div><span className="text-slate-500">Temporal model</span><div className="font-mono text-white">{event.temporal_model || 'No temporal model recorded'}</div></div>
      <div className="sm:col-span-2"><span className="text-slate-500">Place policy evaluation</span><pre className="mt-1 overflow-auto rounded bg-black/40 p-2 text-xs text-slate-300">{JSON.stringify(event.policy_evaluation, null, 2)}</pre></div>
      <div className="sm:col-span-2"><span className="text-slate-500">Pipeline agent trace</span><div className="mt-1 flex flex-wrap gap-2">{event.agents.map((agent) => <span key={agent.agent} className="rounded border border-slate-700 px-2 py-1 font-mono text-[11px] text-slate-300">{agent.agent}: {agent.status}</span>)}</div></div>
      <div className="sm:col-span-2"><span className="text-slate-500">Tracked objects</span><pre className="mt-1 max-h-40 overflow-auto rounded bg-black/40 p-2 text-xs text-slate-300">{JSON.stringify(event.object_tracks, null, 2)}</pre></div>
    </div>
  );
}

export default function ConductReviewPage() {
  const [tab, setTab] = useState<'events' | 'appeals'>('events');
  const [events, setEvents] = useState<PaginatedResult<ConductReviewEvent> | null>(null);
  const [appeals, setAppeals] = useState<PaginatedResult<ConductAppeal> | null>(null);
  const [eventPage, setEventPage] = useState(1);
  const [appealPage, setAppealPage] = useState(1);
  const [eventReasons, setEventReasons] = useState<Record<number, string>>({});
  const [appealResolutions, setAppealResolutions] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setError('');
    try {
      const [eventResult, appealResult] = await Promise.all([
        reviewApi.getPendingEvents(eventPage),
        reviewApi.getPendingAppeals(appealPage),
      ]);
      setEvents(eventResult);
      setAppeals(appealResult);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load the review queue.');
    } finally {
      setLoading(false);
    }
  }, [eventPage, appealPage]);

  useEffect(() => {
    void load();
    const refresh = window.setInterval(() => void load(), 180_000);
    return () => window.clearInterval(refresh);
  }, [load]);

  const decide = async (event: ConductReviewEvent, decision: 'approved' | 'rejected') => {
    const reason = (eventReasons[event.id] || '').trim();
    if (!reason || !event.evidence_available) return;
    setBusy(`event-${event.id}`);
    setError('');
    try {
      const result = await reviewApi.decideEvent(event.id, decision, reason);
      setEventReasons((current) => ({ ...current, [event.id]: '' }));
      await load();
      if (result.karma_delta) setError(`Decision saved. Karma changed by ${result.karma_delta > 0 ? '+' : ''}${result.karma_delta}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the review decision.');
    } finally {
      setBusy(null);
    }
  };

  const resolveAppeal = async (appeal: ConductAppeal, decision: 'upheld' | 'reversed') => {
    const resolution = (appealResolutions[appeal.id] || '').trim();
    if (!resolution || !appeal.detection.evidence_available) return;
    setBusy(`appeal-${appeal.id}`);
    setError('');
    try {
      await reviewApi.resolveAppeal(appeal.id, decision, resolution);
      setAppealResolutions((current) => ({ ...current, [appeal.id]: '' }));
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not resolve the appeal.');
    } finally {
      setBusy(null);
    }
  };

  const pages = tab === 'events' ? events : appeals;
  return (
    <main className="mx-auto max-w-6xl space-y-5 p-4 text-slate-200 sm:p-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-400">Human review</p>
          <h1 className="mt-1 text-2xl font-bold text-white">Conduct review queue</h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-400">Inspect the authorized evidence before deciding. Model output is a proposal; it does not establish intent or change karma by itself.</p>
        </div>
        <button onClick={() => void load()} className="rounded border border-slate-700 px-3 py-2 text-sm hover:border-cyan-500">Refresh evidence links</button>
      </header>

      <div className="flex gap-2 border-b border-slate-800">
        <button onClick={() => setTab('events')} className={`px-4 py-2 text-sm ${tab === 'events' ? 'border-b-2 border-cyan-400 text-cyan-300' : 'text-slate-400'}`}>Events ({events?.count ?? '…'})</button>
        <button onClick={() => setTab('appeals')} className={`px-4 py-2 text-sm ${tab === 'appeals' ? 'border-b-2 border-cyan-400 text-cyan-300' : 'text-slate-400'}`}>Appeals ({appeals?.count ?? '…'})</button>
      </div>

      {error && <div role="status" className="rounded border border-amber-800 bg-amber-950/40 p-3 text-sm text-amber-200">{error}</div>}
      {loading && !pages ? <p className="py-10 text-center text-slate-400">Loading private review data…</p> : null}

      {tab === 'events' && events?.results.map((event) => (
        <article key={event.id} className="grid gap-4 rounded-xl border border-slate-800 bg-[#0d1117] p-4 lg:grid-cols-[minmax(0,1.1fr)_minmax(20rem,0.9fr)]">
          <div className="space-y-3">
            <EvidenceViewer event={event} />
            {!approvalEvidenceReady(event) && <p className="text-xs text-amber-300">Approval needs a video clip, event boundaries, and actor track. Item removal also needs object tracks.</p>}
            <p className="break-all font-mono text-[11px] text-slate-500">Event {event.event_id}</p>
          </div>
          <div className="space-y-4">
            <EventDetails event={event} />
            <label className="block text-sm text-slate-300">Review reason
              <textarea value={eventReasons[event.id] || ''} onChange={(e) => setEventReasons((current) => ({ ...current, [event.id]: e.target.value }))} rows={3} maxLength={2000} className="mt-1 w-full rounded border border-slate-700 bg-[#080c10] p-2 text-white outline-none focus:border-cyan-500" placeholder="Record what the evidence supports and any uncertainty." />
            </label>
            <div className="flex gap-2">
              <button disabled={!approvalEvidenceReady(event) || !(eventReasons[event.id] || '').trim() || busy === `event-${event.id}`} onClick={() => void decide(event, 'approved')} className="rounded bg-emerald-800 px-4 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40">Approve</button>
              <button disabled={!(eventReasons[event.id] || '').trim() || busy === `event-${event.id}`} onClick={() => void decide(event, 'rejected')} className="rounded bg-rose-900 px-4 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40">Reject</button>
            </div>
          </div>
        </article>
      ))}

      {tab === 'appeals' && appeals?.results.map((appeal) => (
        <article key={appeal.id} className="grid gap-4 rounded-xl border border-slate-800 bg-[#0d1117] p-4 lg:grid-cols-[minmax(0,1.1fr)_minmax(20rem,0.9fr)]">
          <div className="space-y-3"><EvidenceViewer event={appeal.detection} /><p className="text-sm text-slate-300">Appeal by <strong>{appeal.appellant_name}</strong>: {appeal.reason}</p></div>
          <div className="space-y-4"><EventDetails event={appeal.detection} />
            <label className="block text-sm text-slate-300">Resolution
              <textarea value={appealResolutions[appeal.id] || ''} onChange={(e) => setAppealResolutions((current) => ({ ...current, [appeal.id]: e.target.value }))} rows={3} maxLength={2000} className="mt-1 w-full rounded border border-slate-700 bg-[#080c10] p-2 text-white outline-none focus:border-cyan-500" placeholder="Explain the appeal outcome." />
            </label>
            <div className="flex gap-2">
              <button disabled={!appeal.detection.evidence_available || !(appealResolutions[appeal.id] || '').trim() || busy === `appeal-${appeal.id}`} onClick={() => void resolveAppeal(appeal, 'upheld')} className="rounded bg-amber-800 px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">Uphold finding</button>
              <button disabled={!(appealResolutions[appeal.id] || '').trim() || busy === `appeal-${appeal.id}`} onClick={() => void resolveAppeal(appeal, 'reversed')} className="rounded bg-cyan-800 px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">Reverse finding</button>
            </div>
          </div>
        </article>
      ))}

      {!loading && pages?.count === 0 && <div className="rounded-xl border border-slate-800 p-10 text-center text-slate-400">No pending {tab}.</div>}
      {pages && pages.count > 0 && <div className="flex items-center justify-between text-sm text-slate-400"><button disabled={!pages.previous} onClick={() => tab === 'events' ? setEventPage((page) => Math.max(1, page - 1)) : setAppealPage((page) => Math.max(1, page - 1))} className="rounded border border-slate-700 px-3 py-2 disabled:opacity-40">Previous</button><span>Page {tab === 'events' ? eventPage : appealPage}</span><button disabled={!pages.next} onClick={() => tab === 'events' ? setEventPage((page) => page + 1) : setAppealPage((page) => page + 1)} className="rounded border border-slate-700 px-3 py-2 disabled:opacity-40">Next</button></div>}
    </main>
  );
}
