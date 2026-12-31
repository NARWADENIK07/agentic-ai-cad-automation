import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuth } from "../../stores/auth";
import { fail, serve } from "../workspace/fake-server";
import { LoginPage, RegisterPage } from "./AuthPages";

// F59 session 5: sign-in and create account. The messages are the ones of the real server (backend/app/auth/service.py).
beforeEach(() => useAuth.setState({ status: "signed_out", profile: null, accessToken: null }));
afterEach(() => vi.unstubAllGlobals());

const page = (what: "login" | "register", answer?: unknown) => {
  serve(answer === undefined ? {} : { [`/auth/${what}`]: answer });
  render(<MemoryRouter>{what === "login" ? <LoginPage /> : <RegisterPage />}</MemoryRouter>);
};
async function submit(button: string) {
  await userEvent.type(screen.getByLabelText("Email"), "ada@example.com");
  await userEvent.type(screen.getByLabelText("Password"), "correct horse battery");
  await userEvent.click(screen.getByRole("button", { name: button }));
  return screen.findByRole("alert");
}

describe("sign in", () => {
  it.each(["login", "register"] as const)("%s says in one sentence what the app is for, and claims nothing about safety", (what) => {
    page(what);
    expect(screen.getByText("Describe a part in plain words and get a CAD file.")).toBeVisible();
    expect(document.body.textContent).not.toMatch(/secure|encrypt|private|safe|certif|you approve/i);
  });
  it("a wrong password: the sentence and the next step are readable", async () => {
    page("login", fail(401, "AUTHENTICATION_REQUIRED", "Email or password is wrong."));
    await submit("Sign in");
    expect(screen.getByText(/Email or password is wrong\./)).toBeVisible();
    expect(screen.getByText(/Check both, then try again\./)).toBeVisible();
  });
  it("the reference number of an error is behind Show details", async () => {
    page("login", fail(401, "AUTHENTICATION_REQUIRED", "Email or password is wrong."));
    await submit("Sign in");
    expect(screen.getByText(/cor_1/)).not.toBeVisible();
  });
  it("too many attempts: says to wait", async () => {
    page("login", fail(429, "RATE_LIMITED", "Too many attempts. Try again later."));
    await submit("Sign in");
    expect(screen.getByText(/Too many attempts\. Wait a minute, then try again\./)).toBeVisible();
  });
});

describe("create account", () => {
  it("the name is optional and the length of the password is said before", () => {
    page("register");
    expect(screen.getByLabelText(/^Name/)).not.toBeRequired();
    expect(screen.getByText("Use 10 to 256 characters.")).toBeVisible();
    expect(screen.getByText(/optional/)).toBeVisible();
  });
  it("closed registration: says whom to ask", async () => {
    page("register", fail(403, "PERMISSION_DENIED", "Registration is closed."));
    await submit("Create account");
    expect(screen.getByText(/Registration is closed\./)).toBeVisible();
    expect(screen.getByText(/Ask the person who runs the server\./)).toBeVisible();
  });
  it("an e-mail that is taken: the sentence of the server is readable", async () => {
    page("register", fail(409, "CONFLICT", "An account with this email already exists."));
    await submit("Create account");
    expect(screen.getByText(/An account with this email already exists\./)).toBeVisible();
  });
});
