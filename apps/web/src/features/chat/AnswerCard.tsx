import { useState } from "react";
import { Link } from "react-router-dom";
import { Card } from "../../components/ui/Card";
import type { Answer, AnswerPassage } from "../../services/knowledge-api";
import { ANSWER_FOOTER, ANSWER_NOTE, leadOf, PASSAGES_LABEL, placeOf, withPassages } from "../knowledge/model";
import { PassageDialog, PassageText } from "../knowledge/PassageViewer";

const describe = (p: AnswerPassage) => [p.document_name, placeOf(p)].filter(Boolean).join(", ");

/** The answer to a question about the project's documents: cited sentences, each with its passage (D-086), or a plain line and the closest passages (F35). */
export function AnswerCard({ answer, projectId }: { answer: Answer; projectId: string }) {
  const [shown, setShown] = useState<AnswerPassage | null>(null);
  const answered = answer.outcome === "answered";
  const passages = (
    <ul className="answer__list" aria-label="Closest passages">
      {answer.passages.map((p) => <li key={p.id}><PassageRow passage={p} onOpen={() => setShown(p)} /></li>)}
    </ul>
  );
  return (
    <Card className="card" role="group" aria-label="Answer from your documents" data-outcome={answer.outcome}>
      {answered ? (
        <>
          <p className="answer__note">{ANSWER_NOTE}</p>
          <div className="prose answer__text">
            {withPassages(answer).map((s, n) => (
              <div key={n}>
                <p>
                  {s.text}
                  {s.cites.map((x) => (
                    <button key={x.passage.id} type="button" className="cite" aria-label={`Source ${x.number}: ${describe(x.passage)}`} onClick={() => setShown(x.passage)}>{x.number}</button>
                  ))}
                </p>
                {s.opens.map((x) => (
                  <figure key={x.passage.id} className="answer__source" aria-label={`Passage ${x.number}`}>
                    <figcaption><span className="cite" aria-hidden="true">{x.number}</span> <strong>{x.passage.document_name}</strong>{placeOf(x.passage) && ` · ${placeOf(x.passage)}`}</figcaption>
                    {x.passage.text === null ? <p className="muted">Document deleted.</p> : <PassageText text={x.passage.text} />}
                  </figure>
                ))}
              </div>
            ))}
          </div>
        </>
      ) : (
        <p className="prose">{leadOf(answer)}</p>
      )}
      {answer.outcome === "no_documents" && <p><Link to={`/projects/${projectId}/knowledge`}>Add documents on the Knowledge page</Link></p>}
      {!answered && answer.passages.length > 0 && (
        answer.outcome === "not_found" ? (
          <details className="fold">
            <summary>{PASSAGES_LABEL}</summary>
            {passages}
          </details>
        ) : (
          <>
            <p className="muted">{PASSAGES_LABEL}</p>
            {passages}
          </>
        )
      )}
      {answered && <p className="card__foot muted">{ANSWER_FOOTER}</p>}
      <PassageDialog passage={shown} onClose={() => setShown(null)} />
    </Card>
  );
}

function PassageRow({ passage, onOpen }: { passage: AnswerPassage; onOpen: () => void }) {
  const place = placeOf(passage);
  return (
    <div className="answer__row">
      <button type="button" className="answer__open" onClick={onOpen}>
        <span><strong>{passage.document_name}</strong>{place && <span className="muted"> · {place}</span>}</span>
      </button>
      {passage.deleted ? <p className="muted">Document deleted.</p> : <p className="answer__excerpt">{passage.text}</p>}
    </div>
  );
}
