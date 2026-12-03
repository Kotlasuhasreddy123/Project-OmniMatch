"use client";

import { useRef, useState } from "react";

type Paper = {
  id?: string;
  title?: string | null;
  publication_year?: number | null;
  type?: string | null;
  is_retracted?: boolean;
  primary_location?: { source?: { display_name?: string | null } | null } | null;
  authorships?: { author?: { display_name?: string | null } | null }[];
};

/** Search only on explicit request; never send a visit, patient label, or transcript. */
export function ResearchPapers() {
  const [query, setQuery] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [papers, setPapers] = useState<Paper[] | null>(null);
  const [submitted, setSubmitted] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const sequence = useRef(0);

  async function search(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const term = query.trim();
    if (!agreed || term.length < 2 || term.length > 100) return;
    const current = ++sequence.current;
    setBusy(true); setError(""); setPapers(null); setSubmitted(term);
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 15000);
    const params = new URLSearchParams({ search: term, "per-page": "5", select: "id,title,publication_year,type,is_retracted,primary_location,authorships" });
    try {
      const response = await fetch(`https://api.openalex.org/works?${params}`, { signal: controller.signal, credentials: "omit", referrerPolicy: "no-referrer" });
      if (!response.ok) throw new Error("Research search is temporarily unavailable.");
      const data = await response.json();
      if (!Array.isArray(data.results)) throw new Error("Research search returned an unexpected response.");
      if (sequence.current === current) setPapers(data.results.filter((paper: Paper) => typeof paper.id === "string" && /^https:\/\/openalex\.org\/W\d+$/.test(paper.id)).slice(0, 5));
    } catch {
      if (sequence.current === current) setError("Could not retrieve papers. Check your connection or try again later.");
    } finally {
      window.clearTimeout(timer);
      if (sequence.current === current) setBusy(false);
    }
  }

  return (
    <section className="visual-card mt-4" aria-labelledby="research-papers-title">
      <p className="eyebrow">Research library</p>
      <h2 id="research-papers-title">Find published research</h2>
      <p>Search general disease or outcome topics in OpenAlex. Read the original paper, assess its study design and date, and check for corrections or retractions. Results do not predict an individual outcome or establish treatment advice.</p>
      <form onSubmit={search} className="mt-4 space-y-3">
        <label htmlFor="research-topic" className="block font-semibold">General research topic</label>
        <input id="research-topic" value={query} onChange={(event) => setQuery(event.target.value)} maxLength={100} placeholder="For example, asthma long-term outcomes" className="w-full rounded-lg border border-slate-300 p-3" />
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" checked={agreed} onChange={(event) => setAgreed(event.target.checked)} className="mt-1" />
          <span>I will enter only a general topic, with no patient names, IDs, notes or other identifying information. My query is sent to OpenAlex.</span>
        </label>
        <button type="submit" disabled={!agreed || query.trim().length < 2 || busy} className="ui-button disabled:opacity-50">{busy ? "Searching research…" : "Search papers"}</button>
      </form>
      <p className="mt-3 text-sm">Source: <a className="underline" href="https://openalex.org/" target="_blank" rel="noopener noreferrer">OpenAlex</a>. The public service may limit requests or be unavailable. Search results may include preprints and are not independently verified.</p>
      {error && <p role="alert" className="mt-3 text-red-700">{error}</p>}
      {papers && <div className="mt-4" aria-live="polite">
        <h3>Results for “{submitted}”</h3>
        {papers.length === 0 ? <p>No papers were returned. Try a broader general topic.</p> : <ul className="mt-3 space-y-3">{papers.map((paper) => <li key={paper.id} className="rounded-lg border border-slate-200 p-4">
          <a className="font-semibold underline" href={paper.id} target="_blank" rel="noopener noreferrer">{paper.title || "Untitled record"}</a>
          <p className="text-sm">{paper.publication_year || "Year unavailable"} · {paper.primary_location?.source?.display_name || "Source unavailable"} · {paper.type || "Type unavailable"}</p>
          <p className="text-sm">{paper.authorships?.slice(0, 3).map((a) => a.author?.display_name).filter(Boolean).join(", ") || "Authors unavailable"}</p>
          {paper.is_retracted && <p className="font-semibold text-red-700">Marked retracted by the index. Do not rely on this paper.</p>}
        </li>)}</ul>}
      </div>}
    </section>
  );
}
