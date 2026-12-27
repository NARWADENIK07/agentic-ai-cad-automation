import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ChipButton } from "../../components/ui/Chip";
import { COPY, humanize, type ChatItem } from "./model";

type Item = Extract<ChatItem, { kind: "clarification" }>;

/** The question in plain words, quick-answer chips, a free-text field. Answers are keyed by the question's `field`. */
export function ClarificationCard({ item, onAnswer }: { item: Item; onAnswer: (answers: Record<string, string> | null) => void }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const done = item.answered !== null;
  const ready = item.questions.every((q) => (values[q.field] ?? "").trim() !== "");
  const set = (field: string, v: string) => setValues((s) => ({ ...s, [field]: v }));

  return (
    <Card className="card card--clarify" role="group" aria-label="Question">
      <p className="prose">{COPY.clarifyLead(item.questions.length)}</p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (ready && !done) onAnswer(Object.fromEntries(item.questions.map((q) => [q.field, (values[q.field] ?? "").trim()])));
        }}
      >
        {item.questions.map((q) => {
          const answer = item.answered?.[q.field] ?? values[q.field] ?? "";
          const inputId = `${item.id}-${q.field}`;
          return (
            <fieldset key={q.field} className="ask" disabled={done}>
              <legend><label htmlFor={inputId}>{q.question}</label></legend>
              <span className="ask__need">Needed to continue</span>
              {q.choices.length > 0 && (
                <div className="ask__chips" role="group" aria-label={`Quick answers for ${humanize(q.field).toLowerCase()}`}>
                  {q.choices.map((c) => (
                    <ChipButton key={c} tone={answer === c ? "selected" : "neutral"} aria-pressed={answer === c} onClick={() => set(q.field, c)}>
                      {q.field === "document_name" ? c : humanize(c)}
                    </ChipButton>
                  ))}
                </div>
              )}
              <input id={inputId} className="ask__input" type="text" autoComplete="off" value={answer} onChange={(e) => set(q.field, e.target.value)} placeholder={q.choices.length ? "Or type an answer" : "Type an answer, with its unit"} />
            </fieldset>
          );
        })}
        {done ? (
          <p className="muted">{item.answered && Object.keys(item.answered).length > 0 ? "Answered by you." : "Cancelled by you."}</p>
        ) : (
          <div className="card__actions">
            <Button type="submit" variant="primary" disabled={!ready}>Answer</Button>
            <Button variant="ghost" onClick={() => onAnswer(null)}>Cancel request</Button>
          </div>
        )}
      </form>
    </Card>
  );
}
