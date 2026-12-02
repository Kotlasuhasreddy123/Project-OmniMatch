import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";
import { AccountProfile } from "@/components/AccountProfile";
import { setToken } from "@/lib/apiClient";
const mockSignOut = jest.fn();
jest.mock("@/lib/passwordless", () => ({accessConfigured: true, authClient: async () => ({getUser: () => ({email: "staff@example.test", firstName: "Staff", lastName: "User"}), signOut: mockSignOut})}));
jest.mock("@/lib/auth", () => ({getCurrentUser: () => ({sub: "staff", role: "CLINICAL_STAFF"})}));

test("profile identifies the signed-in account without owner privileges", async () => {
  render(<AccountProfile />);
  const profile = await screen.findByLabelText("Signed in as staff@example.test");
  fireEvent.click(profile);
  expect(screen.getByText("staff@example.test")).toBeInTheDocument();
  expect(screen.getByText("Clinical staff · Personal workspace")).toBeInTheDocument();
});

test("account menu signs out through the identity provider and clears the local token", async () => {
  sessionStorage.setItem('omni_token', 'fictional-token');
  mockSignOut.mockResolvedValueOnce(undefined);
  render(<AccountProfile />);
  fireEvent.click(await screen.findByLabelText('Signed in as staff@example.test'));
  fireEvent.click(screen.getByRole('button', {name: 'Sign out'}));
  await waitFor(() => expect(mockSignOut).toHaveBeenCalledTimes(1));
  expect(sessionStorage.getItem('omni_token')).toBeNull();
});

test("account menu explains when provider sign-out fails", async () => {
  mockSignOut.mockRejectedValueOnce(new Error('provider unavailable'));
  render(<AccountProfile />);
  fireEvent.click(await screen.findByLabelText('Signed in as staff@example.test'));
  fireEvent.click(screen.getByRole('button', {name: 'Sign out'}));
  expect(await screen.findByRole('alert')).toHaveTextContent('Sign-out did not finish');
});

test("changing accounts clears previous visit drafts but refreshing preserves them", () => {
  const token = (sub: string) => `header.${btoa(JSON.stringify({sub}))}.signature`;
  sessionStorage.clear();
  setToken(token("owner"));
  sessionStorage.setItem("omni_session_id", "owner-visit");
  sessionStorage.setItem("omni_entities", "private draft");
  setToken(token("owner"));
  expect(sessionStorage.getItem("omni_session_id")).toBe("owner-visit");
  setToken(token("staff"));
  expect(sessionStorage.getItem("omni_session_id")).toBeNull();
  expect(sessionStorage.getItem("omni_entities")).toBeNull();
  expect(sessionStorage.getItem("omni_account_sub")).toBe("staff");
});
