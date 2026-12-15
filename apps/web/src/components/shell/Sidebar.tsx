import { useEffect } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../../stores/auth";
import { useChat } from "../../stores/chat";
import { useProjects } from "../../stores/projects";
import { useTheme, type ThemeMode } from "../../stores/theme";
import { IconButton } from "../ui/Button";
import { Menu } from "../ui/Menu";
import { MonitorIcon, MoonIcon, PlusIcon, SettingsIcon, SidebarIcon, SunIcon, UserIcon } from "../ui/icons";
import { Tooltip } from "../ui/Tooltip";

export const THEME_LABEL: Record<ThemeMode, string> = { light: "Light", dark: "Dark", system: "System" };
export const THEME_ICON = { light: <SunIcon />, dark: <MoonIcon />, system: <MonitorIcon /> };

/** The product wordmark is plain text: no logo, no Claude or Anthropic marks. */
export function Wordmark() {
  return <span className="wordmark serif">CAD Studio</span>;
}

export function Sidebar({ rail, onToggle, onNavigate }: { rail: boolean; onToggle: () => void; onNavigate: () => void }) {
  const profile = useAuth((s) => s.profile);
  const signOut = useAuth((s) => s.signOut);
  const { mode, setMode } = useTheme();
  const recents = useChat((c) => c.recents);
  const { items: projects, loaded, currentId, load, select } = useProjects();
  const navigate = useNavigate();
  useEffect(() => void load(), [load]);

  return (
    <nav className={`sidebar ${rail ? "sidebar--rail" : ""}`} aria-label="Main">
      <div className="sidebar__head">
        {!rail && <Wordmark />}
        <Tooltip text={rail ? "Expand sidebar" : "Collapse sidebar"}>
          <IconButton aria-label={rail ? "Expand sidebar" : "Collapse sidebar"} onClick={onToggle}>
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
          <NavLink to="/dashboard" className="sidebar__row sidebar__section-link" onClick={onNavigate}>Dashboard</NavLink>
          <NavLink to="/projects" end className="sidebar__row sidebar__section-link" onClick={onNavigate}>All projects</NavLink>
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
                    <Link to={`/projects/${p.id}`} className="sidebar__row sidebar__recent" aria-current={p.id === currentId ? "true" : undefined} onClick={() => { select(p.id); onNavigate(); }}>
                      <span className="sidebar__account">{p.name}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section aria-labelledby="sb-recents">
            <h2 id="sb-recents" className="sidebar__heading">Recents</h2>
            {recents.length === 0 ? (
              <p className="sidebar__empty">No conversations yet.</p>
            ) : (
              <ul className="sidebar__list">
                {recents.map((r) => (
                  <li key={r.conversationId}>
                    <Link to={`/c/${r.conversationId}`} className="sidebar__row sidebar__recent" onClick={onNavigate}>
                      <span className="sidebar__account">{r.title}</span>
                    </Link>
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
