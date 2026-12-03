import { render, screen } from "@testing-library/react";
import GuidePage from "@/app/guide/page";

test("explains the study ranking and its limits to a new user", () => {
  render(<GuidePage />);
  expect(screen.getByRole("heading", { name: "About OmniMatch" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "How the review ranking works" })).toBeInTheDocument();
  expect(screen.getByText(/Each matched exclusion subtracts 5 points/)).toBeInTheDocument();
  expect(screen.getByText(/no inclusion rules were parsed/i)).toHaveTextContent("matched exclusions");
  expect(screen.getByText(/not SHAP/i)).toHaveTextContent("does not feed those papers into the score");
});
