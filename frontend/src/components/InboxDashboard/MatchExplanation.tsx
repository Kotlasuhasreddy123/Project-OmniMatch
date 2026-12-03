import type { TrialMatch } from "@/types";

/** Explain stored signals without inventing model attributions or paper citations. */
export function MatchExplanation({ match }: { match: TrialMatch }) {
  const linked = match.criterion_evidence || [];
  const found = (match.criterion_breakdown || []).filter((criterion) => criterion.verdict === "MET" && criterion.matched_entity);
  const unresolved = (match.criterion_breakdown || []).filter((criterion) => criterion.verdict === "UNKNOWN" || criterion.verdict === "MISSING");
  return (
    <details className="mt-3 rounded-lg border border-slate-200 p-3">
      <summary className="cursor-pointer font-semibold">Why was this study suggested?</summary>
      <div className="mt-3 space-y-3 text-sm">
        <p>These are preliminary signals from the stored study record and reviewed visit terms. A reviewer must check the original study and visit; this is not a diagnosis, eligibility decision or patient-outcome forecast.</p>
        <div>
          <h5 className="font-semibold">Terms linked to study criteria</h5>
          {linked.length > 0 ? <ul className="mt-1 list-disc space-y-1 pl-5">{linked.map((e, i) => <li key={`${e.excerpt_sha256}-${i}`}><strong>{e.entity_term}</strong> → {e.criterion_text} <span>({e.human_verified ? "reviewed term; link generated automatically" : "link requires verification"})</span></li>)}</ul> : found.length > 0 ? <ul className="mt-1 list-disc space-y-1 pl-5">{found.map((c, i) => <li key={i}><strong>{c.matched_entity}</strong> → {c.criterion_text} <span>(rule match; transcript anchor unavailable)</span></li>)}</ul> : <p>No term-to-criterion links are available for this suggestion.</p>}
        </div>
        <div>
          <h5 className="font-semibold">Information still needed</h5>
          {unresolved.length ? <ul className="mt-1 list-disc space-y-1 pl-5">{unresolved.map((c, i) => <li key={i}>{c.criterion_text} ({c.verdict === "MISSING" ? "missing" : "unknown"})</li>)}</ul> : <p>No missing or unknown structured checks are recorded. This does not confirm eligibility.</p>}
        </div>
        <div>
          <h5 className="font-semibold">How the ranking was calculated</h5>
          <p>{match.score_explanation || "A score breakdown was not saved for this suggestion."}</p>
          <p>The ranking uses similarity and, when available, criterion rules. It is not a SHAP explanation or a probability.</p>
        </div>
        <div>
          <h5 className="font-semibold">Source and research papers</h5>
          <p>{match.status === "SIMULATED" ? "This is a fictional study record." : "Check the current registry record and protocol before acting."} The separate paper search does not supply evidence to this ranking.</p>
          {/^NCT\d{8}$/.test(match.nct_id) && <a className="underline" href={`https://clinicaltrials.gov/study/${match.nct_id}`} target="_blank" rel="noopener noreferrer">Open the registry record</a>}
        </div>
      </div>
    </details>
  );
}
