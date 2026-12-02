'use client';

import { CheckCircle2, CircleAlert, ShieldCheck, XCircle } from "lucide-react";
import clsx from "clsx";
import type { CriterionEvidence, TrialFreshness } from "@/types";

interface TrialTrustPanelProps {
  freshness: TrialFreshness;
  criterionEvidence: CriterionEvidence[];
  nctId: string;
}

const ICONS = {
  READY: CheckCircle2,
  REVIEW: CircleAlert,
  BLOCKED: XCircle,
};

export function TrialTrustPanel({ freshness, criterionEvidence, nctId }: TrialTrustPanelProps) {
  const Icon = ICONS[freshness.level] ?? CircleAlert;
  const color = freshness.level === "READY"
    ? "text-green-700 bg-green-50 border-green-200"
    : freshness.level === "BLOCKED"
      ? "text-red-700 bg-red-50 border-red-200"
      : "text-amber-800 bg-amber-50 border-amber-200";

  return (
    <section aria-label="Match trust and evidence" className="space-y-3">
      <div className={clsx("rounded-lg border p-3", color)}>
        <h4 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider">
          <Icon className="h-4 w-4" aria-hidden="true" />
          {freshness.level === 'BLOCKED' ? 'Referral unavailable' : freshness.level === 'REVIEW' ? 'Check study details before contacting' : 'Registry checks passed — staff review required'}
        </h4>
        <p className="mt-1 text-sm">{freshness.reason}</p>
        <p className="mt-1 text-xs">Next step: {freshness.recommended_action === "ROUTE_TO_COORDINATOR" ? "A coordinator can review this study." : freshness.level === "BLOCKED" ? "Keep this suggestion for review; referral is unavailable." : "Confirm the current study details before contacting a coordinator."}</p>
        <dl className="mt-3 space-y-1 text-xs">
          <div><dt className="inline font-semibold">Stored recruitment status: </dt><dd className="inline">{freshness.registry_status || 'Unknown'}</dd></div>
          <div><dt className="inline font-semibold">Registry record last updated: </dt><dd className="inline">{freshness.last_updated || 'Not available'}</dd></div>
          <div><dt className="inline font-semibold">Stored record evaluated: </dt><dd className="inline">{freshness.evaluated_at ? new Date(freshness.evaluated_at).toLocaleString() : 'Not available'}</dd></div>
        </dl>
        <p className="mt-2 text-xs">The stored update date is not a live availability check. Confirm details with the study site.</p>
        {/^NCT\d{8}$/.test(nctId) && <a className="mt-2 inline-block text-xs underline" href={`https://clinicaltrials.gov/study/${nctId}`} target="_blank" rel="noreferrer">Open the ClinicalTrials.gov record</a>}
      </div>

      <div>
        <h4 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-gray-500">
          <ShieldCheck className="h-4 w-4" aria-hidden="true" />
          Evidence from approved terms
        </h4>
        <p className="mt-1 text-xs text-gray-600">Links are generated automatically, including in older visits. Check the original note and study criterion; a link does not confirm eligibility.</p>
        {criterionEvidence.length === 0 ? (
          <p className="mt-1 text-sm text-gray-600">No approved transcript anchor was available for a matched criterion.</p>
        ) : (
          <ul className="mt-2 space-y-1" aria-label="Automatically linked approved terms">
            {criterionEvidence.map((evidence) => (
              <li key={`${evidence.criterion_text}-${evidence.excerpt_sha256}`} className="text-sm text-gray-700">
                <span className="font-medium">{evidence.entity_term}</span> is linked to {evidence.criterion_text}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
