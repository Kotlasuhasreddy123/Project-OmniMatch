"use client";
import { useState } from "react";
import dynamic from "next/dynamic";
import type { InboxItem } from "@/types";
import { MatchExplanation } from "./MatchExplanation";

const StudyComparisonChart = dynamic(() => import("./StudyComparisonChart"), {
  ssr: false,
  loading: () => <p role="status">Loading study comparison…</p>,
});

export function ResultsOverview({
  items,
  description = "Calculated from the visits in this view. Open a visit in the inbox to inspect its supporting evidence.",
}: {
  items: InboxItem[];
  description?: string;
}) {
  const [order, setOrder] = useState("score");
  const matches = items.flatMap((item) =>
    item.matches.map((match) => ({ ...match, visit: item.session_id })),
  );
  const rules = matches.flatMap((match) => match.criterion_breakdown || []);
  const unresolved = matches.flatMap((match) =>
    (match.criterion_breakdown || [])
      .filter((rule) => rule.verdict === "MISSING" || rule.verdict === "UNKNOWN")
      .map((rule) => ({ study: match.nct_id, visit: match.visit, rule })),
  );
  const groups = [
    { label: "Inclusion terms found", color: "#087f70", count: rules.filter((r) => r.is_inclusion && r.verdict === "MET").length },
    { label: "Potential exclusions found", color: "#c03651", count: rules.filter((r) => !r.is_inclusion && r.verdict === "MET").length },
    { label: "Terms not met", color: "#b45c17", count: rules.filter((r) => r.verdict === "NOT_MET").length },
    { label: "Information missing", color: "#a06408", count: rules.filter((r) => r.verdict === "MISSING").length },
    { label: "Needs verification", color: "#5865b9", count: rules.filter((r) => r.verdict === "UNKNOWN").length },
  ];
  const ranked = [...matches]
    .sort((a, b) =>
      order === "score"
        ? b.enrollment_readiness_score - a.enrollment_readiness_score
        : a.title.localeCompare(b.title),
    )
    .slice(0, 6);
  return (
    <section
      className="results-overview"
      aria-label="Visual summary of filtered results"
    >
      <div className="overview-heading">
        <div>
          <p className="eyebrow">Results overview</p>
          <h2>Your review summary</h2>
        </div>
        <p>{description}</p>
      </div>
      <div className="metric-grid">
        {[
          [items.length, "Visits in view"],
          [matches.length, "Study suggestions"],
          [
            items.filter((i) => i.status === "unread").length,
            "Awaiting review",
          ],
          [
            rules.filter(
              (r) => r.verdict === "MISSING" || r.verdict === "UNKNOWN",
            ).length,
            "Checks to resolve",
          ],
        ].map(([value, label]) => (
          <div className="metric" key={label}>
            <strong>{value}</strong>
            <span>{label}</span>
          </div>
        ))}
      </div>
      {ranked.length > 0 && (
        <section className="visual-card mt-4" aria-label="Study review priorities">
          <h3>Study review priorities</h3>
          <p>Start with the evidence for each suggestion. Counts are preliminary rule checks, not an eligibility decision.</p>
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            {ranked.map((match, index) => {
              const checks = match.criterion_breakdown || [];
              const inclusion = checks.filter((c) => c.is_inclusion && c.verdict === "MET");
              const exclusion = checks.filter((c) => !c.is_inclusion && c.verdict === "MET");
              const pending = checks.filter((c) => c.verdict === "UNKNOWN" || c.verdict === "MISSING");
              return (
                <article key={`${match.visit}-${match.nct_id}-${index}`} className="rounded-xl border border-slate-200 p-4">
                  <h4 className="font-semibold">{match.title}</h4>
                  <p className="text-sm">{match.nct_id} · Visit {match.visit} · Status {match.status}</p>
                  {checks.length ? (
                    <ul className="mt-3 space-y-1 text-sm">
                      <li>{inclusion.length} inclusion {inclusion.length === 1 ? "term" : "terms"} found</li>
                      <li>{exclusion.length} potential {exclusion.length === 1 ? "exclusion" : "exclusions"} to review</li>
                      <li>{pending.length} {pending.length === 1 ? "criterion needs" : "criteria need"} information</li>
                    </ul>
                  ) : <p className="mt-3 text-sm">No structured criterion checks are available for this suggestion.</p>}
                  {exclusion.length > 0 && <p className="mt-2 text-sm font-semibold text-red-700">Possible exclusion: {exclusion[0].criterion_text}. Verify against the protocol.</p>}
                  {pending.length > 0 && <p className="mt-2 text-sm">Information to check: {pending[0].criterion_text}.</p>}
                  {match.status === "SIMULATED" && <p className="mt-2 text-sm">Fictional study; referrals are unavailable.</p>}
                  <MatchExplanation match={match} />
                </article>
              );
            })}
          </div>
        </section>
      )}
      {unresolved.length > 0 && (
        <section className="visual-card mt-4" aria-label="Information to verify">
          <h3>Information to verify next</h3>
          <p>
            These study criteria need more information. Check the source and the
            visit record before deciding whether a criterion is satisfied.
          </p>
          <ul className="mt-3 space-y-3">
            {unresolved.slice(0, 5).map(({ study, visit, rule }, index) => (
              <li key={`${visit}-${study}-${index}`} className="rounded-lg border border-slate-200 p-3">
                <strong>{rule.criterion_text}</strong>
                <p className="text-sm">{study} · Visit {visit} · {rule.is_inclusion ? "Inclusion criterion" : "Exclusion criterion"} · {rule.verdict === "MISSING" ? "Missing" : "Needs verification"}</p>
              </li>
            ))}
          </ul>
          {unresolved.length > 5 && <p className="mt-3 text-sm">Showing 5 of {unresolved.length} checks. Open each visit for all criteria.</p>}
        </section>
      )}
      {ranked.length > 0 && (
        <div className="visual-card mt-4">
          <h3>Compare the review scores</h3>
          <p>
            Compare the top six study suggestions. Scores help order a review; they are not a chance of enrollment. The numerical list is available below.
          </p>
          <StudyComparisonChart
            data={ranked.map((m, index) => ({
              name: `${index + 1}. ${m.nct_id}`,
              score: Math.max(
                0,
                Math.min(100, m.enrollment_readiness_score || 0),
              ),
            }))}
          />
        </div>
      )}
      <div className="visual-grid">
        <div className="visual-card">
          <h3>Evidence coverage</h3>
          <p>
            Criterion checks across suggestions in view. Repeated criteria are
            counted per suggestion.
          </p>
          <div className="coverage-bar" aria-hidden="true">
            {groups.map((g) => (
              <span
                key={g.label}
                style={{
                  background: g.color,
                  width: `${rules.length ? (g.count / rules.length) * 100 : 0}%`,
                }}
              />
            ))}
          </div>
          <dl>
            {groups.map((g) => (
              <div className="legend-row" key={g.label}>
                <dt>
                  <i style={{ background: g.color }} />
                  {g.label}
                </dt>
                <dd>{g.count}</dd>
              </div>
            ))}
          </dl>
          {!rules.length && (
            <p>
              No criterion data yet. Complete a visit to populate this chart.
            </p>
          )}
        </div>
        <div className="visual-card">
          <div className="flex flex-wrap justify-between gap-3">
            <h3>Study comparison</h3>
            <label className="text-sm">
              Order by{" "}
              <select
                className="rounded border p-2"
                value={order}
                onChange={(e) => setOrder(e.target.value)}
              >
                <option value="score">Review score</option>
                <option value="title">Study title</option>
              </select>
            </label>
          </div>
          <p>
            Up to six suggestions. Scores rank results; they do not measure
            accuracy or chance of enrollment.
          </p>
          {ranked.map((m, index) => (
            <div className="ranking-row" key={`${m.nct_id}-${index}`}>
              <div>
                <span>{m.conditions.join(", ") || m.title}</span>
                <small>
                  {m.visit} · {m.nct_id}
                </small>
              </div>
              <div className="ranking-track">
                <span
                  style={{
                    width: `${Math.max(0, Math.min(100, m.enrollment_readiness_score || 0))}%`,
                  }}
                />
              </div>
              <strong>
                {Math.round(m.enrollment_readiness_score || 0)}
                <small>/100</small>
              </strong>
            </div>
          ))}
          {!ranked.length && (
            <p>
              No suggestions in this selection. Check the approved information
              and study catalog coverage.
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
