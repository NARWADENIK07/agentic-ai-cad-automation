import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Details } from "../../components/ui/Details";
import { RetryIcon, WarnIcon } from "../../components/ui/icons";
import { errorHelp, type ChatItem } from "./model";

type Item = Extract<ChatItem, { kind: "error" }>;

/** What happened, why in one line, what to do next, a retry when the error is retryable. The code is behind "Show details" (F59). */
export function ErrorCard({ item, onRetry }: { item: Item; onRetry: () => void }) {
  const help = errorHelp(item.error);
  return (
    <Card className="card card--error" role="alert">
      <p className="card__lead"><WarnIcon /> {item.error.message}</p>
      <p><span className="muted">Why: </span><span>{help.why}</span></p>
      <p><span className="muted">Next: </span><span>{help.next}</span></p>
      {item.retryText && (
        <div className="card__actions">
          <Button onClick={onRetry}><RetryIcon /> Retry</Button>
        </div>
      )}
      <Details><p className="mono muted">{item.error.code}{item.error.correlation_id ? ` · ${item.error.correlation_id}` : ""}</p></Details>
    </Card>
  );
}
