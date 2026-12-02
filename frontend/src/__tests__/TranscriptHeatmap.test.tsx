import { render, screen } from "@testing-library/react";
import { TranscriptHeatmap } from "@/components/TranscriptHeatmap/TranscriptHeatmap";

it("shows separate scores for repeated words", () => {
  render(<TranscriptHeatmap transcription="pain and pain" wordConfidences={[
    { word: "pain", confidence: 0.2 }, { word: "and", confidence: 0.8 },
    { word: "pain", confidence: 0.95 },
  ]} />);
  expect(screen.getByTitle("Confidence: 20%")).toHaveTextContent("pain");
  expect(screen.getByTitle("Confidence: 95%")).toHaveTextContent("pain");
});

it("withholds all colors when tokens do not align", () => {
  render(<TranscriptHeatmap transcription="no pain" wordConfidences={[
    { word: "pain", confidence: 0.9 },
  ]} />);
  expect(screen.getByText(/could not be aligned/i)).toBeInTheDocument();
  expect(screen.queryByTitle(/Confidence:/)).not.toBeInTheDocument();
});

it("does not invent a score when one is missing", () => {
  render(<TranscriptHeatmap transcription="pain" wordConfidences={[
    { word: "pain", confidence: null },
  ]} />);
  expect(screen.queryByTitle(/Confidence:/)).not.toBeInTheDocument();
});
