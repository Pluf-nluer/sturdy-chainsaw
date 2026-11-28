// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import SecurityPage from "../src/accounts/SecurityPage";
import * as api from "../src/api/accounts";
vi.mock("../src/api/accounts", () => ({
  registrationRules: vi.fn(),
  currentAccount: vi.fn(),
  sendVerificationCode: vi.fn(),
  confirmVerificationCode: vi.fn(),
  sendPasswordRecovery: vi.fn(),
  resetAccountPassword: vi.fn(),
  changeAccountPassword: vi.fn(),
}));
const owner = { id: "10", displayName: "Avery Stone", role: "CUSTOMER" };
beforeEach(() => {
  vi.resetAllMocks();
  api.registrationRules.mockResolvedValue({
    password: { minLength: 12, maxLength: 128 },
  });
  api.currentAccount.mockResolvedValue(owner);
});
afterEach(cleanup);
const enter = (label, value) =>
  fireEvent.change(screen.getByLabelText(label, { exact: true }), {
    target: { value },
  });
async function verification() {
  render(<SecurityPage />);
  await screen.findByRole("button", { name: "Verify email", exact: true });
  enter("Email, phone number or username", "avery_stone");
  enter("Account password", "Original-password-537!");
}
it("requires credentials and never sends an email on mount", async () => {
  render(<SecurityPage />);
  await screen.findByRole("button", { name: "Verify email", exact: true });
  expect(api.sendVerificationCode).not.toHaveBeenCalled();
  fireEvent.click(
    screen.getByRole("button", { name: "Send verification code" }),
  );
  expect(await screen.findByText("Enter your current password.")).toBeTruthy();
  enter("Email, phone number or username", "avery_stone");
  enter("Account password", "Original-password-537!");
  fireEvent.click(
    screen.getByRole("button", { name: "Send verification code" }),
  );
  await waitFor(() =>
    expect(api.sendVerificationCode).toHaveBeenCalledWith(
      "avery_stone",
      "Original-password-537!",
    ),
  );
  expect(await screen.findByText(/Your request was accepted/)).toBeTruthy();
  expect(api.confirmVerificationCode).not.toHaveBeenCalled();
});
it("can use an existing code without signing in automatically", async () => {
  await verification();
  enter("Confirmation code", "mail-code");
  fireEvent.click(
    screen.getByRole("button", { name: "Verify email", exact: true }),
  );
  expect(
    await screen.findByRole("heading", { name: "Your email is verified." }),
  ).toBeTruthy();
  expect(api.confirmVerificationCode).toHaveBeenCalledWith(
    "avery_stone",
    "Original-password-537!",
    "mail-code",
  );
  expect(api.currentAccount).not.toHaveBeenCalled();
  expect(screen.queryByLabelText("Account password")).toBeNull();
});
it("clears the old code when the verification account changes", async () => {
  await verification();
  enter("Confirmation code", "private-code");
  enter("Email, phone number or username", "riley_hayes");
  expect(screen.getByLabelText("Confirmation code").value).toBe("");
});
it("does not repeat an uncertain verification or claim success", async () => {
  api.confirmVerificationCode.mockRejectedValue(
    Object.assign(new Error("lost"), { uncertain: true }),
  );
  await verification();
  enter("Confirmation code", "mail-code");
  fireEvent.click(
    screen.getByRole("button", { name: "Verify email", exact: true }),
  );
  expect(
    await screen.findByRole("heading", {
      name: "Check your account before trying again.",
    }),
  ).toBeTruthy();
  expect(api.confirmVerificationCode).toHaveBeenCalledTimes(1);
  expect(
    screen.queryByRole("heading", { name: "Your email is verified." }),
  ).toBeNull();
});
it("keeps recovery acceptance generic", async () => {
  render(<SecurityPage mode="recover" />);
  await screen.findByRole("button", {
    name: "Request reset code",
    exact: true,
  });
  enter("Registered email address", "avery.stone@fuzcake.set");
  fireEvent.click(
    screen.getByRole("button", { name: "Request reset code", exact: true }),
  );
  expect(
    await screen.findByRole("heading", { name: "Check your email." }),
  ).toBeTruthy();
  expect(api.sendPasswordRecovery).toHaveBeenCalledWith(
    "avery.stone@fuzcake.set",
  );
  expect(
    screen.getByText(/We do not confirm whether an account exists/),
  ).toBeTruthy();
});
it("checks confirmation before resetting a password", async () => {
  render(<SecurityPage mode="reset" />);
  await screen.findByRole("button", { name: "Reset password", exact: true });
  enter("Confirmation code", "reset-code");
  enter("New password", "New-password-537!");
  enter("Confirm new password", "Different-password-537!");
  fireEvent.click(
    screen.getByRole("button", { name: "Reset password", exact: true }),
  );
  expect(
    await screen.findByText("Enter the same new password in both fields."),
  ).toBeTruthy();
  expect(api.resetAccountPassword).not.toHaveBeenCalled();
  enter("Confirm new password", "New-password-537!");
  fireEvent.click(
    screen.getByRole("button", { name: "Reset password", exact: true }),
  );
  expect(
    await screen.findByRole("heading", { name: "Your password has changed." }),
  ).toBeTruthy();
  expect(api.resetAccountPassword).toHaveBeenCalledWith(
    "reset-code",
    "New-password-537!",
  );
});
it("binds password change to the signed-in account", async () => {
  render(<SecurityPage mode="change" />);
  await screen.findByRole("button", { name: "Change password", exact: true });
  enter("Current password", "Original-password-537!");
  enter("New password", "New-password-537!");
  enter("Confirm new password", "New-password-537!");
  fireEvent.click(
    screen.getByRole("button", { name: "Change password", exact: true }),
  );
  expect(
    await screen.findByRole("heading", { name: "Your password has changed." }),
  ).toBeTruthy();
  expect(api.changeAccountPassword).toHaveBeenCalledWith(
    "Original-password-537!",
    "New-password-537!",
    "10",
  );
});
it("preserves edits for the same session and clears them for a different owner", async () => {
  render(<SecurityPage mode="change" />);
  await screen.findByRole("button", { name: "Change password", exact: true });
  enter("New password", "New-password-537!");
  fireEvent(window, new Event("focus"));
  await screen.findByRole("button", { name: "Change password", exact: true });
  expect(screen.getByLabelText("New password", { exact: true }).value).toBe(
    "New-password-537!",
  );
  api.currentAccount.mockResolvedValue({ ...owner, id: "11" });
  fireEvent(window, new Event("focus"));
  expect(
    await screen.findByRole("heading", {
      name: "Your signed-in account changed.",
    }),
  ).toBeTruthy();
  expect(screen.queryByLabelText("New password", { exact: true })).toBeNull();
  expect(api.changeAccountPassword).not.toHaveBeenCalled();
});
it("does not show a protected password form to a guest", async () => {
  api.currentAccount.mockResolvedValue(null);
  render(<SecurityPage mode="change" />);
  expect(
    await screen.findByRole("heading", {
      name: "Sign in to change your password.",
    }),
  ).toBeTruthy();
  expect(screen.queryByLabelText("Current password")).toBeNull();
});
