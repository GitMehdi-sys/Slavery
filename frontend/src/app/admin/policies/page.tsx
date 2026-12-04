'use client';

import React, { FormEvent, useCallback, useEffect, useState } from 'react';
import { Building2, Camera, Clock3, Plus, RefreshCw, ShieldCheck } from 'lucide-react';
import { policyApi } from '@/lib/api';
import type { ConductPolicy, Place, PlaceSchedule, PlaceZone } from '@/lib/types';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const inputClass = 'w-full rounded-lg border border-[#263747] bg-[#080c10] px-3 py-2 text-sm text-slate-100 placeholder:text-slate-600 focus:border-[#00d4ff] focus:outline-none';
const labelClass = 'mb-1 block text-[10px] font-mono uppercase tracking-wide text-slate-400';

function unwrap<T>(result: { results: T[] } | T[]): T[] {
  return Array.isArray(result) ? result : result.results;
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="block"><span className={labelClass}>{label}</span>{children}</label>;
}

function Section({ title, detail, icon: Icon, children }: { title: string; detail: string; icon: typeof Building2; children: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-[#1e2d3d] bg-[#0d1117]">
      <div className="flex items-start gap-3 border-b border-[#1e2d3d] px-5 py-4">
        <Icon className="mt-0.5 h-4 w-4 text-[#00d4ff]" />
        <div><h2 className="font-mono text-sm font-bold text-white">{title}</h2><p className="mt-1 text-xs text-slate-400">{detail}</p></div>
      </div>
      <div className="grid gap-5 p-5 lg:grid-cols-[minmax(0,1fr)_minmax(280px,0.85fr)]">{children}</div>
    </section>
  );
}

export default function SitePoliciesPage() {
  const [places, setPlaces] = useState<Place[]>([]);
  const [zones, setZones] = useState<PlaceZone[]>([]);
  const [schedules, setSchedules] = useState<PlaceSchedule[]>([]);
  const [policies, setPolicies] = useState<ConductPolicy[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [placeForm, setPlaceForm] = useState({ name: '', slug: '', timezone: '' });
  const [zoneForm, setZoneForm] = useState({ place: '', name: '', node_id: '', stream_id: '', polygon: '' });
  const [scheduleForm, setScheduleForm] = useState({ place: '', name: '', weekdays: [] as number[], starts_at: '', ends_at: '', grace_period_minutes: '', effective_from: '', effective_until: '' });
  const [policyForm, setPolicyForm] = useState({ place: '', zone: '', action_key: '', label: '', point_delta: '', schedule: '', grace_period_minutes: '0', cooldown_seconds: '60', daily_cap: '5', effective_from: '', effective_until: '' });

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [placeResult, zoneResult, scheduleResult, policyResult] = await Promise.all([
        policyApi.listPlaces(), policyApi.listZones(), policyApi.listSchedules(), policyApi.listConduct(),
      ]);
      setPlaces(unwrap(placeResult));
      setZones(unwrap(zoneResult));
      setSchedules(unwrap(scheduleResult));
      setPolicies(unwrap(policyResult));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load site configuration.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const submit = async (event: FormEvent, save: () => Promise<unknown>, success: string) => {
    event.preventDefault();
    setBusy(true); setError(''); setNotice('');
    try {
      await save();
      setNotice(success);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save configuration.');
    } finally { setBusy(false); }
  };

  const placeName = (id: number) => places.find((place) => place.id === id)?.name ?? `Place ${id}`;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="font-mono text-[10px] tracking-[0.2em] text-[#00d4ff]">SITE CONFIGURATION</p>
          <h1 className="mt-1 text-2xl font-black text-white">Places, schedules &amp; conduct</h1>
          <p className="mt-2 max-w-3xl text-sm text-slate-400">Set the real site context used by policy evaluation. Time rules use the place timezone; observed conduct still requires evidence and human review.</p>
        </div>
        <button onClick={() => void load()} disabled={loading} className="inline-flex items-center gap-2 rounded-lg border border-[#263747] px-3 py-2 font-mono text-xs text-slate-300 hover:border-[#00d4ff] disabled:opacity-50"><RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> REFRESH</button>
      </div>

      {(error || notice) && <div role="status" className={`rounded-lg border px-4 py-3 text-sm ${error ? 'border-rose-500/40 bg-rose-950/30 text-rose-200' : 'border-emerald-500/40 bg-emerald-950/30 text-emerald-200'}`}>{error || notice}</div>}
      <div className="rounded-lg border border-amber-500/30 bg-amber-950/20 px-4 py-3 text-xs leading-relaxed text-amber-100"><strong>Configure verified details only.</strong> Add the real place, camera identifiers, local schedule, and published rules. Negative point changes must stay under reviewer control. Attendance is determined from check-in events and schedules, never from a video frame.</div>

      <Section title="Place" detail="Create a site and set its IANA timezone, for example the timezone used by its official operating schedule." icon={Building2}>
        <form className="grid content-start gap-3 sm:grid-cols-2" onSubmit={(e) => void submit(e, async () => {
          await policyApi.createPlace({ ...placeForm, is_active: true }); setPlaceForm({ name: '', slug: '', timezone: '' });
        }, 'Place created.') }>
          <Field label="Place name"><input required className={inputClass} value={placeForm.name} onChange={(e) => setPlaceForm({ ...placeForm, name: e.target.value })} placeholder="Actual venue name" /></Field>
          <Field label="URL slug"><input required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" className={inputClass} value={placeForm.slug} onChange={(e) => setPlaceForm({ ...placeForm, slug: e.target.value })} placeholder="venue-name" /></Field>
          <Field label="IANA timezone"><input required className={inputClass} value={placeForm.timezone} onChange={(e) => setPlaceForm({ ...placeForm, timezone: e.target.value })} placeholder="e.g. Africa/Casablanca" /></Field>
          <div className="flex items-end"><button disabled={busy} className="inline-flex items-center gap-2 rounded-lg bg-[#00d4ff] px-4 py-2 text-xs font-bold text-[#080c10] disabled:opacity-50"><Plus className="h-4 w-4" /> ADD PLACE</button></div>
        </form>
        <div className="space-y-2">{places.length ? places.map((p) => <div key={p.id} className="flex items-center justify-between rounded-lg border border-[#1e2d3d] bg-[#080c10] px-3 py-2 text-xs"><span className="text-slate-200">{p.name}<span className="ml-2 text-slate-500">{p.slug}</span></span><span className="text-slate-400">{p.timezone}</span></div>) : <p className="rounded-lg border border-dashed border-[#263747] p-4 text-xs text-slate-500">No places configured.</p>}</div>
      </Section>

      <Section title="Camera zone" detail="Bind a named zone to the node and stream that actually observe it. Polygon is optional normalized [x, y] points." icon={Camera}>
        <form className="grid content-start gap-3 sm:grid-cols-2" onSubmit={(e) => void submit(e, async () => {
          await policyApi.createZone({ place: Number(zoneForm.place), name: zoneForm.name, node_id: zoneForm.node_id, stream_id: Number(zoneForm.stream_id), polygon: zoneForm.polygon.trim() ? JSON.parse(zoneForm.polygon) as number[][] : [], is_active: true });
          setZoneForm({ place: '', name: '', node_id: '', stream_id: '', polygon: '' });
        }, 'Camera zone created.') }>
          <Field label="Place"><select required className={inputClass} value={zoneForm.place} onChange={(e) => setZoneForm({ ...zoneForm, place: e.target.value })}><option value="">Choose a place</option>{places.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
          <Field label="Zone name"><input required className={inputClass} value={zoneForm.name} onChange={(e) => setZoneForm({ ...zoneForm, name: e.target.value })} placeholder="Actual zone name" /></Field>
          <Field label="Edge node ID"><input required className={inputClass} value={zoneForm.node_id} onChange={(e) => setZoneForm({ ...zoneForm, node_id: e.target.value })} placeholder="Registered node identifier" /></Field>
          <Field label="Stream ID"><input required type="number" min="0" className={inputClass} value={zoneForm.stream_id} onChange={(e) => setZoneForm({ ...zoneForm, stream_id: e.target.value })} placeholder="Stream identifier" /></Field>
          <Field label="Polygon JSON (optional)"><input className={inputClass} value={zoneForm.polygon} onChange={(e) => setZoneForm({ ...zoneForm, polygon: e.target.value })} placeholder="[[0.1,0.1],[0.9,0.1],[0.9,0.9]]" /></Field>
          <div className="flex items-end"><button disabled={busy || !places.length} className="inline-flex items-center gap-2 rounded-lg bg-[#00d4ff] px-4 py-2 text-xs font-bold text-[#080c10] disabled:opacity-50"><Plus className="h-4 w-4" /> ADD ZONE</button></div>
        </form>
        <div className="space-y-2">{zones.length ? zones.map((z) => <div key={z.id} className="rounded-lg border border-[#1e2d3d] bg-[#080c10] px-3 py-2 text-xs"><span className="text-slate-200">{z.name}</span><span className="ml-2 text-slate-500">{placeName(z.place)} · {z.node_id} / stream {z.stream_id}</span></div>) : <p className="rounded-lg border border-dashed border-[#263747] p-4 text-xs text-slate-500">No camera zones configured.</p>}</div>
      </Section>

      <Section title="Operating schedule" detail="Weekdays use Monday=0 through Sunday=6. Punctuality is based on attendance check-ins against this schedule." icon={Clock3}>
        <form className="grid content-start gap-3 sm:grid-cols-2" onSubmit={(e) => void submit(e, async () => {
          await policyApi.createSchedule({ place: Number(scheduleForm.place), name: scheduleForm.name, weekdays: scheduleForm.weekdays, starts_at: scheduleForm.starts_at, ends_at: scheduleForm.ends_at, grace_period_minutes: Number(scheduleForm.grace_period_minutes), effective_from: scheduleForm.effective_from || null, effective_until: scheduleForm.effective_until || null, is_active: true });
          setScheduleForm({ place: '', name: '', weekdays: [], starts_at: '', ends_at: '', grace_period_minutes: '', effective_from: '', effective_until: '' });
        }, 'Schedule created.') }>
          <Field label="Place"><select required className={inputClass} value={scheduleForm.place} onChange={(e) => setScheduleForm({ ...scheduleForm, place: e.target.value })}><option value="">Choose a place</option>{places.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
          <Field label="Schedule name"><input required className={inputClass} value={scheduleForm.name} onChange={(e) => setScheduleForm({ ...scheduleForm, name: e.target.value })} placeholder="Published shift name" /></Field>
          <Field label="Start time"><input required type="time" className={inputClass} value={scheduleForm.starts_at} onChange={(e) => setScheduleForm({ ...scheduleForm, starts_at: e.target.value })} /></Field>
          <Field label="End time"><input required type="time" className={inputClass} value={scheduleForm.ends_at} onChange={(e) => setScheduleForm({ ...scheduleForm, ends_at: e.target.value })} /></Field>
          <Field label="Grace period (minutes)"><input required type="number" min="0" className={inputClass} value={scheduleForm.grace_period_minutes} onChange={(e) => setScheduleForm({ ...scheduleForm, grace_period_minutes: e.target.value })} /></Field>
          <div><span className={labelClass}>Operating days</span><div className="flex flex-wrap gap-1.5">{WEEKDAYS.map((day, index) => <button key={day} type="button" aria-pressed={scheduleForm.weekdays.includes(index)} onClick={() => setScheduleForm({ ...scheduleForm, weekdays: scheduleForm.weekdays.includes(index) ? scheduleForm.weekdays.filter((d) => d !== index) : [...scheduleForm.weekdays, index].sort() })} className={`rounded-md border px-2 py-1.5 text-xs ${scheduleForm.weekdays.includes(index) ? 'border-[#00d4ff] bg-[#00d4ff]/15 text-[#00d4ff]' : 'border-[#263747] text-slate-400'}`}>{day}</button>)}</div></div>
          <Field label="Effective from (optional)"><input type="date" className={inputClass} value={scheduleForm.effective_from} onChange={(e) => setScheduleForm({ ...scheduleForm, effective_from: e.target.value })} /></Field>
          <Field label="Effective until (optional)"><input type="date" className={inputClass} value={scheduleForm.effective_until} onChange={(e) => setScheduleForm({ ...scheduleForm, effective_until: e.target.value })} /></Field>
          <div className="flex items-end"><button disabled={busy || !places.length || !scheduleForm.weekdays.length} className="inline-flex items-center gap-2 rounded-lg bg-[#00d4ff] px-4 py-2 text-xs font-bold text-[#080c10] disabled:opacity-50"><Plus className="h-4 w-4" /> ADD SCHEDULE</button></div>
        </form>
        <div className="space-y-2">{schedules.length ? schedules.map((s) => <div key={s.id} className="rounded-lg border border-[#1e2d3d] bg-[#080c10] px-3 py-2 text-xs"><span className="text-slate-200">{s.name}</span><span className="ml-2 text-slate-500">{placeName(s.place)} · {s.starts_at}–{s.ends_at} · {s.grace_period_minutes}m grace</span></div>) : <p className="rounded-lg border border-dashed border-[#263747] p-4 text-xs text-slate-500">No schedules configured.</p>}</div>
      </Section>

      <Section title="Conduct policy" detail="Use the site’s published policy. Potential negative outcomes remain inactive until a reviewer confirms the evidence." icon={ShieldCheck}>
        <form className="grid content-start gap-3 sm:grid-cols-2" onSubmit={(e) => void submit(e, async () => {
          await policyApi.createConduct({ place: Number(policyForm.place), zone: policyForm.zone ? Number(policyForm.zone) : null, action_key: policyForm.action_key, label: policyForm.label, point_delta: Number(policyForm.point_delta), schedule: policyForm.schedule ? Number(policyForm.schedule) : null, grace_period_minutes: Number(policyForm.grace_period_minutes), cooldown_seconds: Number(policyForm.cooldown_seconds), daily_cap: Number(policyForm.daily_cap), requires_human_review: true, is_active: true, effective_from: policyForm.effective_from || null, effective_until: policyForm.effective_until || null });
          setPolicyForm({ place: '', zone: '', action_key: '', label: '', point_delta: '', schedule: '', grace_period_minutes: '0', cooldown_seconds: '60', daily_cap: '5', effective_from: '', effective_until: '' });
        }, 'Conduct policy created.') }>
          <Field label="Place"><select required className={inputClass} value={policyForm.place} onChange={(e) => setPolicyForm({ ...policyForm, place: e.target.value, zone: '', schedule: '' })}><option value="">Choose a place</option>{places.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
          <Field label="Action key"><input required pattern="[a-zA-Z0-9_-]+" className={inputClass} value={policyForm.action_key} onChange={(e) => setPolicyForm({ ...policyForm, action_key: e.target.value })} placeholder="Published policy identifier" /></Field>
          <Field label="Policy label"><input required className={inputClass} value={policyForm.label} onChange={(e) => setPolicyForm({ ...policyForm, label: e.target.value })} placeholder="Plain-language policy title" /></Field>
          <Field label="Point change"><input required type="number" className={inputClass} value={policyForm.point_delta} onChange={(e) => setPolicyForm({ ...policyForm, point_delta: e.target.value })} placeholder="Enter the approved value" /></Field>
          <Field label="Zone (optional)"><select className={inputClass} value={policyForm.zone} onChange={(e) => setPolicyForm({ ...policyForm, zone: e.target.value })}><option value="">All zones</option>{zones.filter((z) => String(z.place) === policyForm.place).map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}</select></Field>
          <Field label="Schedule (optional)"><select className={inputClass} value={policyForm.schedule} onChange={(e) => setPolicyForm({ ...policyForm, schedule: e.target.value })}><option value="">No schedule restriction</option>{schedules.filter((s) => String(s.place) === policyForm.place).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field label="Grace period (minutes)"><input required type="number" min="0" className={inputClass} value={policyForm.grace_period_minutes} onChange={(e) => setPolicyForm({ ...policyForm, grace_period_minutes: e.target.value })} /></Field>
          <Field label="Cooldown (seconds)"><input required type="number" min="0" className={inputClass} value={policyForm.cooldown_seconds} onChange={(e) => setPolicyForm({ ...policyForm, cooldown_seconds: e.target.value })} /></Field>
          <Field label="Daily cap"><input required type="number" min="0" className={inputClass} value={policyForm.daily_cap} onChange={(e) => setPolicyForm({ ...policyForm, daily_cap: e.target.value })} /></Field>
          <Field label="Effective from (optional)"><input type="date" className={inputClass} value={policyForm.effective_from} onChange={(e) => setPolicyForm({ ...policyForm, effective_from: e.target.value })} /></Field>
          <Field label="Effective until (optional)"><input type="date" className={inputClass} value={policyForm.effective_until} onChange={(e) => setPolicyForm({ ...policyForm, effective_until: e.target.value })} /></Field>
          <div className="flex items-end"><button disabled={busy || !places.length} className="inline-flex items-center gap-2 rounded-lg bg-[#00d4ff] px-4 py-2 text-xs font-bold text-[#080c10] disabled:opacity-50"><Plus className="h-4 w-4" /> ADD POLICY</button></div>
          <p className="sm:col-span-2 text-[11px] leading-relaxed text-slate-500">Human review is mandatory for every conduct policy. Avoid policies targeting protected traits or relying on ambiguous appearance; use evidence tied to a clearly defined action and the applicable local rule.</p>
        </form>
        <div className="space-y-2">{policies.length ? policies.map((p) => <div key={p.id} className="rounded-lg border border-[#1e2d3d] bg-[#080c10] px-3 py-2 text-xs"><div className="flex justify-between gap-2"><span className="text-slate-200">{p.label}</span><span className={p.point_delta < 0 ? 'text-rose-300' : 'text-emerald-300'}>{p.point_delta > 0 ? '+' : ''}{p.point_delta}</span></div><div className="mt-1 text-slate-500">{placeName(p.place)} · {p.action_key} · {p.requires_human_review ? 'review required' : 'review disabled'}</div></div>) : <p className="rounded-lg border border-dashed border-[#263747] p-4 text-xs text-slate-500">No conduct policies configured.</p>}</div>
      </Section>
    </div>
  );
}
