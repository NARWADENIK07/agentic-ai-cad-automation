import { useState } from "react";
import { Link } from "react-router-dom";
import { Card } from "../../components/ui/Card";
import type { Answer, AnswerPassage } from "../../services/knowledge-api";
import { ANSWER_FOOTER, leadOf, PASSAGES_LABEL, placeOf, sourcesOf } from "../knowledge/model";
import { PassageDialog } from "../knowledge/PassageViewer";

const describe = (p: AnswerPassage) => [p.document_name, placeOf(p)].filter(Boolean).join(", ");

/** The answer to a question about the project's documents: cited sentences, or a plain line and the closest passages (F35). */
export function AnswerCard({ answer, projectId }: { answer: Answer; projectId: string }) {
  const [shown, setShown] = useState<AnswerPassage | null>(null);
  const answered = answer.outcome === "answered";
  const sources = sourcesOf(answer);
  const passages = (
    <ul className="answer__list" aria-label="Closest passages">
      {answer.passages.map((p) => <li key={p.id}><PassageRow passage={p} onOpen={() => setShown(p)} /></li>)}
    </ul>
  );
  return (
    <Card className="card" role="group" aria-label="Answer from your documents" data-outcome={answer.outcome}>
      {answered ? (
        <div className="prose answer__text">
          {answer.sentences.map((s, n) => (
            <p key={n}>
              {s.text}
              {sources.filter((x) => s.citations.includes(x.passage.id)).map((x) => (
                <button key={x.passage.id} type="button" className="cite" aria-label={`Source ${x.number}: ${describe(x.passage)}`} onClick={() => setShown(x.passage)}>{x.number}</button>
              ))}
            </p>
          ))}
        </div>
      ) : (
        <p className="prose">{leadOf(answer)}</p>
      )}
      {answered && (
        <ol className="answer__list answer__list--sources" aria-label="Sources">
          {sources.map((x) => <li key={x.passage.id}><PassageRow passage={x.passage} number={x.number} onOpen={() => setShown(x.passage)} /></li>)}
        </ol>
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

function PassageRow({ passage, number, onOpen }: { passage: AnswerPassage; number?: number; onOpen: () => void }) {
  const place = placeOf(passage);
  return (
    <div className="answer__row">
      <button type="button" className="answer__open" onClick={onOpen}>
        {number !== undefined && <span className="cite" aria-hidden="true">{number}</span>}
        <span><strong>{passage.document_name}</strong>{place && <span className="muted"> · {place}</span>}</span>
      </button>
      {passage.deleted ? <p className="muted">Document deleted.</p> : number === undefined && <p className="answer__excerpt">{passage.text}</p>}
    </div>
  );
}
