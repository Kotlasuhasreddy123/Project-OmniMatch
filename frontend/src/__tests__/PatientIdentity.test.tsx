import { fireEvent, render, screen } from "@testing-library/react";
import { PatientIdentity } from "@/components/PatientIdentity/PatientIdentity";

test("accepts a fictional name and number and preserves older labels", () => {
  render(<PatientIdentity sessionId="patient-id-test" />);
  const field = screen.getByRole("textbox", { name: "PATIENT ID" });
  fireEvent.change(field, { target: { value: "mike-01" } });
  expect(field).toHaveValue("MIKE-01");
  expect(field).toHaveAttribute("aria-invalid", "false");
  fireEvent.change(field, { target: { value: "MIKE" } });
  expect(field).toHaveAttribute("aria-invalid", "true");
  expect(screen.getByRole("alert")).toHaveTextContent("fictional name, a hyphen, and a number");
  fireEvent.change(field, { target: { value: "DEMO-TEST" } });
  expect(field).toHaveAttribute("aria-invalid", "false");
});
