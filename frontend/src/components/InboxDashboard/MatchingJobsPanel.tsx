"use client";
import { useCallback, useEffect, useState } from 'react';
import { getMatchingJobs, retryMatchingJob, type MatchingJob } from '@/lib/apiClient';

export function MatchingJobsPanel({onRefresh}: {onRefresh: () => Promise<void>}) {
  const [jobs, setJobs] = useState<MatchingJob[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    try { setJobs((await getMatchingJobs()).jobs); setError(null); }
    catch { setError('Processing status is unavailable. Refresh the inbox or check your connection.'); }
  }, []);
  useEffect(() => {
    void refresh();
    const timer = setInterval(() => void refresh(), 15_000);
    return () => clearInterval(timer);
  }, [refresh]);
  async function retry(sessionId: string) {
    setBusy(sessionId); setError(null);
    try { await retryMatchingJob(sessionId); await refresh(); await onRefresh(); }
    catch { setError('Could not retry this visit. Refresh and try again.'); }
    finally { setBusy(null); }
  }
  if (!jobs.length && !error) return null;
  return <section className="mb-5 rounded-xl border border-amber-200 bg-amber-50 p-5" aria-labelledby="processing-jobs-title">
    <h2 id="processing-jobs-title" className="font-semibold">Visits being processed</h2>
    <p className="mt-2 text-sm">These visits are saved for processing. Results appear in your inbox when ready.</p>
    <ul className="mt-3 space-y-3">{jobs.map(job => <li key={job.session_id} className="rounded-lg bg-white p-3 text-sm">
      <p className="break-all">Visit: {job.session_id}</p>
      <p>{job.state === 'failed' ? 'Processing stopped after several attempts. Check the search service and study catalog, then retry this visit.' : job.state === 'running' ? 'Processing now.' : 'Waiting to process or retry. A missing result can mean the search service or study catalog is unavailable.'}</p>
      {job.state === 'failed' && <button className="ui-button ui-button-small mt-2" disabled={busy !== null} onClick={() => void retry(job.session_id)}>{busy === job.session_id ? 'Retrying…' : 'Retry this visit'}</button>}
    </li>)}</ul>
    {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}
  </section>;
}
