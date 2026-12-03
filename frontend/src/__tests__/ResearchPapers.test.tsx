import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ResearchPapers } from "@/components/ResearchPapers/ResearchPapers";

const originalFetch = global.fetch;
afterEach(() => { global.fetch = originalFetch; jest.restoreAllMocks(); });

test("requires an explicit general-topic search and links to validated source records", async () => {
  const fetchMock = jest.fn().mockResolvedValue({ ok: true, json: async () => ({ results: [
    { id: "https://openalex.org/W12345", title: "Asthma outcomes", publication_year: 2025, type: "article", is_retracted: false, primary_location: { source: { display_name: "Example journal" } }, authorships: [{ author: { display_name: "Researcher A" } }] },
    { id: "https://bad.example/W123", title: "Untrusted link" },
    { id: "https://openalex.org/W6789", title: "Retracted paper", is_retracted: true },
  ] }) } as Response);
  global.fetch = fetchMock;
  render(<ResearchPapers />);
  fireEvent.change(screen.getByLabelText("General research topic"), { target: { value: "asthma outcomes" } });
  expect(screen.getByRole("button", { name: "Search papers" })).toBeDisabled();
  expect(fetchMock).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Search papers" }));
  const paper = await screen.findByRole("link", { name: "Asthma outcomes" });
  expect(paper).toHaveAttribute("href", "https://openalex.org/W12345");
  expect(screen.queryByText("Untrusted link")).not.toBeInTheDocument();
  expect(screen.getByText(/Marked retracted/)).toBeInTheDocument();
  const [url, options] = fetchMock.mock.calls[0];
  expect(String(url)).toContain("search=asthma+outcomes");
  expect(options?.credentials).toBe("omit");
  expect(options?.referrerPolicy).toBe("no-referrer");
});

test("reports a service failure without inventing papers", async () => {
  global.fetch = jest.fn().mockResolvedValue({ ok: false } as Response);
  render(<ResearchPapers />);
  fireEvent.change(screen.getByLabelText("General research topic"), { target: { value: "asthma" } });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Search papers" }));
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Could not retrieve papers"));
});
