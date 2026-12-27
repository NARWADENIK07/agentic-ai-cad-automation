import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { ErrorCard } from "./ErrorCard";

/** F57-REFUSAL-HINT (D-082): a shape the studio cannot build is the studio's limit, not the CAD system's. */
const show = (reason?: string, code = "CAPABILITY_UNSUPPORTED") => {
  render(<ErrorCard item={{ id: "e1", kind: "error", retryText: null, error: { code, message: "Sample.", retryable: false, ...(reason === undefined ? {} : { reason }) } }} onRetry={vi.fn()} />);
  return screen.getByRole("alert");
};

test.each([
  ["unsupported_shape", "Describe one of the shapes above, with its dimensions."],
  ["no_shape_named", "Name the shape you want, with its dimensions."],
])("%s is explained as a limit of the studio", (reason, next) => {
  const card = show(reason);
  expect(card).toHaveTextContent("Why: This is a limit of the studio, not of the CAD system.");
  expect(card).toHaveTextContent(`Next: ${next}`);
  expect(card).not.toHaveTextContent("another CAD system");
});

test.each([[undefined], ["another_reason"], ["constructor"], [""]])("the old text stays when the reason is %j", (reason) => {
  const card = show(reason);
  expect(card).toHaveTextContent("Why: The connected CAD system cannot do this yet.");
  expect(card).toHaveTextContent("Next: Change the request or pick another CAD system.");
});

test("a reason of another code changes nothing", () => {
  expect(show("unsupported_shape", "EXECUTION_FAILED")).toHaveTextContent("Why: A CAD step failed.");
});
