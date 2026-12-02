/** Build PHI-minimized transcript anchors for approved entities.
 *
 * Raw transcript text remains in the browser session.  The server receives
 * the approved entity, offsets, and a SHA-256 digest of the cited text only.
 */

import type { ClinicalEntity, EvidenceSpan } from "@/types";

async function sha256(value: string): Promise<string> {
  const data = new TextEncoder().encode(value);
  const digest = await crypto.subtle.digest("SHA-256", data);
  return Array.from(new Uint8Array(digest))
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}

export async function buildEvidenceSpans(
  transcript: string,
  entities: ClinicalEntity[]
): Promise<EvidenceSpan[]> {
  const approved = entities.filter(
    (entity) => entity.status === "approved" && !entity.negated && entity.context === "patient"
  );

  return Promise.all(
    approved.flatMap((entity) => {
      // A repeated term could refer to different people or negated statements.
      // Without an explicitly selected source span, do not guess which one was approved.
      const escaped = entity.term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      if (!escaped) return [];
      const occurrences = Array.from(transcript.matchAll(
        new RegExp(`(?<![\\p{L}\\p{N}_])${escaped}(?![\\p{L}\\p{N}_])`, "giu")
      ));
      if (occurrences.length !== 1 || occurrences[0].index === undefined) return [];
      const start = occurrences[0].index;
      const end = start + occurrences[0][0].length;
      return [{ entity, start, end }];
    }).map(async ({ entity, start, end }) => ({
      entity_term: entity.term,
      // JavaScript offsets count UTF-16 units; the backend uses Unicode code points.
      start_char: Array.from(transcript.slice(0, start)).length,
      end_char: Array.from(transcript.slice(0, end)).length,
      excerpt_sha256: await sha256(transcript.slice(start, end)),
      confidence: entity.confidence,
      human_verified: true,
    }))
  );
}
