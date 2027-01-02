import { useEffect, useRef } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Skeleton } from "../../components/ui/Skeleton";
import { useToast } from "../../components/ui/Toast";
import { Button } from "../../components/ui/Button";
import { useArtifacts } from "../../stores/artifacts";
import { useChat } from "../../stores/chat";
import { useLayout } from "../../stores/layout";
import { useProjects } from "../../stores/projects";
import { Home } from "../home/Home";
import { ConfirmationCard } from "../intake/ConfirmationCard";
import { formatUsd } from "../workspace/model";
import { AnswerCard } from "./AnswerCard";
import { ClarificationCard } from "./ClarificationCard";
import { Composer } from "./Composer";
import { ErrorCard } from "./ErrorCard";
import { AssistantMessage, UserMessage } from "./Message";
import { PlanCard } from "./PlanCard";
import { ToolSteps } from "./ToolSteps";
import { ValidationCard } from "./ValidationCard";
import "./chat.css";

/** `/` is a new chat (greeting + centered composer); `/c/:conversationId` is a conversation (thread + docked composer). */
export function ChatPage() {
  const { conversationId: routeId } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const chat = useChat();
  const end = useRef<HTMLDivElement>(null);
  const linkedProject = useSearchParams()[0].get("project");

  // A link from an assistant (F58) names the project. Go there first; the address then stays without it.
  useEffect(() => {
    if (!routeId || !linkedProject) return;
    if (/^proj_\w+$/.test(linkedProject)) useProjects.getState().select(linkedProject);
    navigate(`/c/${routeId}`, { replace: true });
  }, [routeId, linkedProject, navigate]);

  useEffect(() => {
    void useChat.getState().init();
  }, []);
  useEffect(() => {
    const s = useChat.getState();
    if (linkedProject) return; // the effect above comes back here without it
    if (routeId && s.conversationId !== routeId) void s.open(routeId);
    if (!routeId && (s.conversationId || s.items.length)) s.reset();
  }, [routeId, linkedProject]);
  // the first message creates the conversation: move to its address without reloading it
  useEffect(() => {
    if (!routeId && chat.conversationId && chat.items.length > 0) navigate(`/c/${chat.conversationId}`, { replace: true });
  }, [routeId, chat.conversationId, chat.items.length, navigate]);
  useEffect(() => {
    if (chat.notice) {
      toast.show(chat.notice);
      useChat.setState({ notice: null });
    }
  }, [chat.notice, toast]);
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [chat.items]);

  const shown = useArtifacts((a) => a.shown);
  const panelOpen = useLayout((l) => l.panelOpen);
  const empty = chat.items.length === 0 && !chat.loading && !routeId;
  return (
    <>
      <div className="sr-only" role="status" aria-live="polite" data-testid="announcer">{chat.announcement}</div>
      {empty ? (
        <Home />
      ) : (
        <div className="thread">
          <div className="thread__items" aria-label="Conversation" role="log">
            {chat.loading && <Skeleton width="60%" height={20} />}
            {chat.items.map((item) => {
              switch (item.kind) {
                case "user": return <UserMessage key={item.id} text={item.text} drawing={item.drawing} />;
                case "drawing": return <ConfirmationCard key={item.id} item={item} projectId={chat.projectId ?? ""} onUnit={(u) => void chat.decideDrawing([], u)} onDecide={(d) => void chat.decideDrawing(d)} onCancel={() => void chat.decideDrawing(null)} />;
                case "assistant": return <AssistantMessage key={item.id} text={item.text} animate={item.animate} />;
                case "steps": return <ToolSteps key={item.id} item={item} />;
                case "clarification": return <ClarificationCard key={item.id} item={item} onAnswer={(a) => void chat.answer(a)} />;
                case "plan": return <PlanCard key={`${item.id} ${item.approval.plan_hash}`} item={item} onApprove={() => void chat.approve()} onReject={() => void chat.reject()} onEdit={(a) => void chat.edit(a)} />;
                case "validation": return <ValidationCard key={item.id} item={item} />;
                case "answer": return <AnswerCard key={item.id} answer={item.answer} projectId={chat.projectId ?? ""} />;
                case "error": return <ErrorCard key={item.id} item={item} onRetry={() => void chat.retry()} />;
              }
            })}
            {shown && !panelOpen && (
              <div className="open-preview" data-testid="open-preview">
                <p>{shown.artifacts.length > 0 ? `Result ready · ${shown.artifacts.length} file${shown.artifacts.length === 1 ? "" : "s"}` : "Result ready"}</p>
                <Button onClick={() => useLayout.getState().openPanel()}>Open preview</Button>
              </div>
            )}
            {chat.usedModel && (
              <p className="muted" data-testid="used-model">
                Read by <span className="mono">{chat.usedModel.id}</span> · {chat.usedModel.is_local ? "local model" : `cloud model · ${formatUsd(chat.usedModel.cost_usd)}`}
              </p>
            )}
            <div ref={end} />
          </div>
          <div className="thread__dock">
            {chat.stream === "reconnecting" && <p className="muted" role="status">Reconnecting to the live stream…</p>}
            <Composer placeholder="Reply, or describe another change…" />
          </div>
        </div>
      )}
    </>
  );
}
