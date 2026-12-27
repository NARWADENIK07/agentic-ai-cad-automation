import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { ClarificationCard } from "./ClarificationCard";

const card = (field: string, choices: string[], onAnswer = vi.fn()) => {
  const item = { kind: "clarification" as const, id: "q", requestId: "req_1", questions: [{ field, question: "Which one?", choices }], answered: null };
  render(<ClarificationCard item={item} onAnswer={onAnswer} />);
  return onAnswer;
};

test("a name is offered as it is written and sent like that (D-081)", async () => {
  const onAnswer = card("document_name", ["cover_a_2", "box"]);
  await userEvent.click(screen.getByRole("button", { name: "cover_a_2" }));
  await userEvent.click(screen.getByRole("button", { name: "Answer" }));
  expect(onAnswer).toHaveBeenCalledWith({ document_name: "cover_a_2" });
});

test("other choices stay in plain words", () => {
  card("hole_reference", ["plate_edges"]);
  expect(screen.getByRole("button", { name: "Plate edges" })).toBeTruthy();
});
