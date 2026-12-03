import { render, screen, within } from "@testing-library/react";
import { MatchExplanation } from "@/components/InboxDashboard/MatchExplanation";
import type { TrialMatch } from "@/types";

test("explains stored links and limitations without attributing research papers", () => {
  const match = {
    nct_id: "NCT12345678", status: "RECRUITING", score_explanation: "Semantic similarity: 50% (×0.35)",
    criterion_evidence: [{ entity_term: "asthma", criterion_text: "Asthma diagnosis", excerpt_sha256: "abc", start_char: 1, end_char: 7, human_verified: true }],
    criterion_breakdown: [{ criterion_text: "Lung function", verdict: "UNKNOWN", is_inclusion: true, matched_entity: null }],
  } as TrialMatch;
  render(<MatchExplanation match={match} />);
  const detail = screen.getByText("Why was this study suggested?").parentElement!;
  expect(within(detail).getByText("asthma")).toBeInTheDocument();
  expect(detail).toHaveTextContent("Asthma diagnosis");
  expect(detail).toHaveTextContent("Lung function (unknown)");
  expect(detail).toHaveTextContent("paper search does not supply evidence");
  expect(detail).toHaveTextContent("not a SHAP explanation");
  expect(within(detail).getByRole("link", { name: "Open the registry record", hidden: true })).toHaveAttribute("href", "https://clinicaltrials.gov/study/NCT12345678");
});

test("does not imply transcript anchors or missing checks when no data was recorded", () => {
  const match = { nct_id: "DEMO-001", status: "SIMULATED", criterion_evidence: [], criterion_breakdown: [], score_explanation: "" } as unknown as TrialMatch;
  const { container } = render(<MatchExplanation match={match} />);
  expect(container).toHaveTextContent("No term-to-criterion links are available");
  expect(container).toHaveTextContent("does not confirm eligibility");
  expect(container).toHaveTextContent("fictional study record");
  expect(container.querySelector("a")).toBeNull();
});
