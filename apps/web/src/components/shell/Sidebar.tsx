import { useEffect } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../../stores/auth";
import { useChat } from "../../stores/chat";
import { useProjects } from "../../stores/projects";
import { useTheme, type ThemeMode } from "../../stores/theme";
import { IconButton } from "../ui/Button";
import { Menu } from "../ui/Menu";
import { ChatsIcon, DashboardIcon, FolderIcon, MonitorIcon, MoonIcon, PlusIcon, SettingsIcon, SidebarIcon, SunIcon, UserIcon } from "../ui/icons";
import { Tooltip } from "../ui/Tooltip";

export const THEME_LABEL: Record<ThemeMode, string> = { light: "Light", dark: "Dark", system: "System" };
export const THEME_ICON = { light: <SunIcon />, dark: <MoonIcon />, system: <MonitorIcon /> };

/** The product wordmark is plain text: no logo, no Claude or Anthropic marks. */
export function Wordmark() {
  return <span className="wordmark serif">CAD Studio</span>;
}

export function Sidebar({ rail, onToggle, onNavigate }: { rail: boolean; onToggle: (to?: "recents") => void; onNavigate: () => void }) {
  const profile = useAuth((s) => s.profile);
  const signOut = useAuth((s) => s.signOut);
  const { mode, setMode } = useTheme();
  const recents = useChat((c) => c.recents);
  const recentsState = useChat((c) => c.recentsState);
  const { items: projects, loaded, currentId, load, select } = useProjects();
  const navigate = useNavigate();
  useEffect(() => void load(), [load]);
  // Asked for here, so it does not matter which page is opened first. The chat page asks again when it opens.
  useEffect(() => {
    if (useChat.getState().recents.length === 0) void useChat.getState().refreshRecents();
  }, []);
  const working = projects.find((p) => p.id === currentId);

  return (
    <nav className={`sidebar ${rail ? "sidebar--rail" : ""}`} aria-label="Main">
      <div className="sidebar__head">
        {!rail && <Wordmark />}
        <Tooltip text={rail ? "Expand sidebar" : "Collapse sidebar"}>
          <IconButton aria-label={rail ? "Expand sidebar" : "Collapse sidebar"} onClick={() => onToggle()}>
            <SidebarIcon />
          </IconButton>
        </Tooltip>
      </div>

      <Link to="/" className="sidebar__new" onClick={onNavigate} aria-label={rail ? "New chat" : undefined}>
        <PlusIcon />
        {!rail && <span>New chat</span>}
      </Link>

      {!rail && (
        <div className="sidebar__links">
          <NavLink to="/dashboard" className="sidebar__row sidebar__section-link" onClick={onNavigate}><DashboardIcon />Dashboard</NavLink>
          <NavLink to="/projects" end className="sidebar__row sidebar__section-link" onClick={onNavigate}><FolderIcon />All projects</NavLink>
        </div>
      )}
      {rail && (
        <div className="sidebar__links">
          <Tooltip text="Dashboard"><NavLink to="/dashboard" className="ui-icon-button" aria-label="Dashboard"><DashboardIcon /></NavLink></Tooltip>
          <Tooltip text="All projects"><NavLink to="/projects" className="ui-icon-button" aria-label="All projects"><FolderIcon /></NavLink></Tooltip>
          <Tooltip text="Recent chats"><IconButton aria-label="Recent chats" onClick={() => onToggle("recents")}><ChatsIcon /></IconButton></Tooltip>
        </div>
      )}

      {!rail && (
        <div className="sidebar__scroll">
          <section aria-labelledby="sb-projects">
            <h2 id="sb-projects" className="sidebar__heading">Projects</h2>
            {loaded && projects.length === 0 ? (
              <p className="sidebar__empty">No projects yet. Describe a part to create the first one.</p>
            ) : (
              <ul className="sidebar__list">
                {projects.map((p) => (
                  <li key={p.id}>
                    <NavLink to={`/projects/${p.id}`} className="sidebar__row sidebar__recent" onClick={() => { select(p.id); onNavigate(); }}>
                      <span className="sidebar__account">{p.name}</span>
                      {p.id === currentId && <><span className="sidebar__dot" title="Current project" aria-hidden="true" /><span className="sr-only">, current project</span></>}
                    </NavLink>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section aria-labelledby="sb-recents" data-recents tabIndex={-1}>
            <h2 id="sb-recents" className="sidebar__heading">{working ? `Recent chats in ${working.name}` : "Recent chats"}</h2>
            {recents.length === 0 ? (
              <p className="sidebar__empty">{recentsState === "ready" ? "No conversations yet." : recentsState === "failed" ? "The chats could not be loaded." : "Loading chats"}</p>
            ) : (
              <ul className="sidebar__list">
                {recents.map((r) => (
                  <li key={r.conversationId}>
                    <NavLink to={`/c/${r.conversationId}`} className="sidebar__row sidebar__recent" onClick={onNavigate}>
                      <span className="sidebar__account">{r.title}</span>
                    </NavLink>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}

      <div className="sidebar__foot">
        <Menu
          label="Settings"
          up
          triggerClassName={rail ? "ui-icon-button" : "sidebar__row"}
          trigger={
            <>
              <SettingsIcon />
              {!rail && <span>Settings</span>}
            </>
          }
          items={[
            ...(["light", "dark", "system"] as const).map((m) => ({
              id: m,
              label: `Theme: ${THEME_LABEL[m]}${mode === m ? " (current)" : ""}`,
              icon: THEME_ICON[m],
              onSelect: () => setMode(m),
            })),
            { id: "all", label: "All settings", icon: <SettingsIcon />, onSelect: () => { navigate("/settings"); onNavigate(); } },
          ]}
        />
        <Menu
          label="Account"
          up
          triggerClassName={rail ? "ui-icon-button" : "sidebar__row"}
          trigger={
            <>
              <UserIcon />
              {!rail && <span className="sidebar__account">{profile?.display_name || profile?.email || "Account"}</span>}
            </>
          }
          items={[
            { id: "who", label: profile?.email ?? "Signed in", disabled: true, onSelect: () => {} },
            { id: "out", label: "Sign out", onSelect: () => void signOut() },
          ]}
        />
      </div>
    </nav>
  );
}
