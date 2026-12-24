'use client';

import React, { useEffect, useMemo, useState } from 'react';
import { AlertCircle, ImagePlus, LoaderCircle, ScanLine, Upload } from 'lucide-react';
import { detectionTestApi } from '@/lib/api';
import type { UploadDetectionFrame, UploadDetectionResult } from '@/lib/api';

const formatTime = (ms: number) => `${(ms / 1000).toFixed(1)}s`;
const previewTypes = ['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/webm'];

type Size = { width: number; height: number };

function DetectionOverlay({ frame, width, height, display }: Size & { frame?: UploadDetectionFrame; display: Size }) {
  if (!frame) return null;
  return (
    <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox={`0 0 ${display.width} ${display.height}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
      {/* The browser may apply a pixel aspect ratio to the decoded video. */}
      <g transform={`scale(${display.width / width} ${display.height / height})`}>
        {frame.detections.map((detection, index) => {
          const [x1, y1, x2, y2] = detection.box;
          const boxWidth = Math.max(0, x2 - x1);
          const boxHeight = Math.max(0, y2 - y1);
          const label = `${detection.label} ${Math.round(detection.confidence * 100)}%`;
          const labelWidth = Math.min(width, Math.max(90, label.length * 8 + 12));
          return (
            <g key={`${detection.label}-${index}`}>
              <rect x={x1} y={y1} width={boxWidth} height={boxHeight} fill="none" stroke="#00ff88" strokeWidth={Math.max(2, width / 450)} />
              <rect x={x1} y={Math.max(0, y1 - 25)} width={labelWidth} height="24" rx="3" fill="#00ff88" />
              <text x={x1 + 6} y={Math.max(17, y1 - 8)} fill="#06110b" fontSize={Math.max(14, width / 65)} fontWeight="700">{label}</text>
            </g>
          );
        })}
      </g>
    </svg>
  );
}

export default function DetectionUploadPage() {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<UploadDetectionResult | null>(null);
  const [objectUrl, setObjectUrl] = useState('');
  const [videoSize, setVideoSize] = useState<Size | null>(null);
  const [videoTime, setVideoTime] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!file) {
      setObjectUrl('');
      return;
    }
    const url = URL.createObjectURL(file);
    const resource = new URL(url);
    if (resource.protocol !== 'blob:' || resource.origin !== window.location.origin) {
      URL.revokeObjectURL(url);
      setError('Could not create a local preview.');
      return;
    }
    // Only use the opaque path of a browser-issued, same-origin blob.
    setObjectUrl(`blob:${resource.pathname}`);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const activeFrame = useMemo(() => {
    if (!result?.frames.length) return undefined;
    if (result.media_type === 'image') return result.frames[0];
    const timeMs = videoTime * 1000;
    return result.frames.reduce((closest, candidate) =>
      Math.abs(candidate.timestamp_ms - timeMs) < Math.abs(closest.timestamp_ms - timeMs) ? candidate : closest,
    );
  }, [result, videoTime]);

  const chooseFile = (next: File | null) => {
    let message = '';
    if (next && !previewTypes.includes(next.type)) message = 'Choose a JPEG, PNG, WebP, MP4 or WebM file.';
    else if (next && next.size > 32 * 1024 * 1024) message = 'Choose a file of 32 MiB or less.';
    if (message || next !== file) setObjectUrl('');
    setFile(message ? null : next);
    setVideoSize(null);
    setResult(null);
    setError(message);
    setVideoTime(0);
  };

  const analyze = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!file) return;
    setBusy(true);
    setError('');
    setResult(null);
    try {
      setResult(await detectionTestApi.analyzeUpload(file));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not analyze this file.');
    } finally {
      setBusy(false);
    }
  };

  const display = result?.media_type === 'video' ? videoSize : result;
  const count = activeFrame?.detections.length ?? 0;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header>
        <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-400">Model test</p>
        <h1 className="mt-1 text-2xl font-bold text-white">Upload a photo or video</h1>
        <p className="mt-2 max-w-3xl text-sm text-slate-400">Run the checked-in YOLO11 model on a file and inspect its person and object detections. Video is sampled at roughly one frame per second, up to 60 frames. The uploaded file is processed temporarily and is not added to detection history.</p>
      </header>

      <div role="note" className="rounded-lg border border-amber-700/50 bg-amber-950/30 p-4 text-sm leading-relaxed text-amber-100">
        <strong>COCO objects only.</strong> Each frame is analyzed independently. Person tracking, names, conduct judgments and ratings (including −1 and −2) are unavailable.
      </div>

      <form onSubmit={analyze} className="flex flex-col gap-3 rounded-xl border border-[#1e2d3d] bg-[#111820] p-4 sm:flex-row sm:items-center">
        <label className="flex min-h-12 flex-1 cursor-pointer items-center gap-3 rounded-lg border border-dashed border-slate-600 px-4 py-3 hover:border-cyan-500">
          <ImagePlus className="h-5 w-5 shrink-0 text-cyan-400" />
          <span className="min-w-0 flex-1 truncate text-sm text-slate-200">{file?.name ?? 'JPEG, PNG, WebP, MP4 or WebM · 32 MiB max'}</span>
          <input type="file" disabled={busy} accept={previewTypes.join(',')} className="sr-only" onChange={(event) => chooseFile(event.target.files?.[0] ?? null)} />
        </label>
        <button type="submit" disabled={!file || busy} className="inline-flex min-h-12 items-center justify-center gap-2 rounded-lg bg-cyan-500 px-5 font-mono text-xs font-black text-slate-950 disabled:cursor-not-allowed disabled:opacity-40">
          {busy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
          {busy ? 'ANALYZING…' : 'RUN DETECTOR'}
        </button>
      </form>

      {error && <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-800 bg-rose-950/40 p-3 text-sm text-rose-200"><AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />{error}</div>}

      {file && objectUrl && (
        <section className="grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(17rem,0.7fr)]">
          <div className="space-y-3">
            <div className="relative mx-auto w-full max-h-[70vh] overflow-hidden rounded-xl border border-[#1e2d3d] bg-black" style={display ? { aspectRatio: `${display.width} / ${display.height}` } : undefined}>
              {file.type.startsWith('video/') ? (
                <video
                  key={objectUrl} src={objectUrl} controls playsInline
                  onLoadedMetadata={({ currentTarget }) => setVideoSize({
                    width: currentTarget.videoWidth, height: currentTarget.videoHeight,
                  })}
                  onTimeUpdate={(event) => setVideoTime(event.currentTarget.currentTime)}
                  className="block h-full w-full object-contain object-center"
                />
              ) : (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={objectUrl} alt="Selected upload preview" className={result ? 'block h-full w-full object-contain' : 'block h-auto max-h-[70vh] w-full object-contain'} />
              )}
              {result && display && <DetectionOverlay display={display} frame={activeFrame} width={result.width} height={result.height} />}
            </div>
            {result?.media_type === 'video' && <p className="text-xs text-slate-500">Nearest sampled frame: {activeFrame ? formatTime(activeFrame.timestamp_ms) : '—'}</p>}
          </div>

          <aside className="space-y-3 rounded-xl border border-[#1e2d3d] bg-[#111820] p-4">
            <h2 className="flex items-center gap-2 font-mono text-sm font-bold text-white"><ScanLine className="h-4 w-4 text-emerald-400" /> Detection results</h2>
            {!result ? <p className="text-sm text-slate-500">Run the detector to see labels and boxes.</p> : <>
              <p className="text-xs text-slate-400">{count} object{count === 1 ? '' : 's'} in the displayed sample{result.media_type === 'video' ? ` · ${result.frames.length} frames analyzed` : ''}</p>
              <div className="max-h-96 space-y-2 overflow-y-auto">
                {activeFrame?.detections.map((detection, index) => (
                  <div key={`${detection.label}-${index}`} className="flex items-center justify-between gap-3 rounded-lg border border-[#263747] bg-[#080c10] px-3 py-2 text-sm">
                    <span className="font-medium capitalize text-emerald-300">{detection.label}</span>
                    <span className="font-mono text-xs text-slate-400">{Math.round(detection.confidence * 100)}%</span>
                  </div>
                ))}
                {!count && <p className="rounded-lg border border-dashed border-slate-700 p-4 text-sm text-slate-500">No objects detected in this sample.</p>}
              </div>
              <p className="border-t border-slate-800 pt-3 text-xs leading-relaxed text-slate-500">{result.message}</p>
            </>}
          </aside>
        </section>
      )}
    </div>
  );
}
