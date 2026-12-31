/**
 * When a person leaves (sign-out, or a session that ended by itself), what this page remembers of that person's work is
 * emptied, and answers still on their way are dropped, before the next person signs in (F59-NEXT-PERSON).
 * This is about what the page shows. What a person may read is decided by the server.
 */
import { endSession } from "../services/api";
import { useArtifacts } from "./artifacts";
import { useAuth } from "./auth";
import { useChat } from "./chat";
import { useLayout } from "./layout";
import { useProjects } from "./projects";

useAuth.subscribe((now, before) => {
  if (!before.profile || now.profile?.id === before.profile.id) return;
  endSession();
  useChat.getState().forget(); // also the preview and the attached file
  useArtifacts.setState(useArtifacts.getInitialState());
  useProjects.setState({ items: [], loaded: false, currentId: null });
  useLayout.getState().closePanel();
  localStorage.removeItem("cadstudio.project");
});
