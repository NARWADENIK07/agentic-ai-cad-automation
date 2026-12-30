/** Who did it, in names (F59). The server records user ids; the names come from the members of the organization and the own profile. */
import { adminApi, type Member } from "../../services/admin-api";
import { useAuth } from "../../stores/auth";
import { useLoad } from "./ui";

export type Person = Pick<Member, "user_id" | "display_name" | "email">;

/** The rules decide a low-risk plan without a person; the server records them as "policy". */
const RULES = "policy";

export interface People {
  name: (id: string) => string;
  known: (id: string) => boolean;
  /** Everyone the app can name, by name. */
  options: { id: string; name: string }[];
}

/** Two people with the same name are told apart by their e-mail. */
export function peopleOf(members: Person[]): People {
  const names = new Map<string, string>([[RULES, "The approval rules"]]);
  const same = (p: Person) => members.filter((m) => m.display_name.trim().toLowerCase() === p.display_name.trim().toLowerCase()).length > 1;
  for (const m of members) names.set(m.user_id, !m.display_name.trim() ? m.email : same(m) ? `${m.display_name} (${m.email})` : m.display_name);
  return {
    name: (id) => names.get(id) ?? `Unknown person (${id.length > 12 ? `${id.slice(0, 12)}…` : id})`,
    known: (id) => names.has(id),
    options: [...names].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name)),
  };
}

/** `failed`: the member list could not be read, so members are shown as unknown too. */
export function usePeople(): People & { ready: boolean; failed: boolean } {
  const me = useAuth((s) => s.profile);
  const org = useLoad(async () => adminApi.organization(), "people");
  const members: Person[] = org.data?.members ?? [];
  const own = me && !members.some((m) => m.user_id === me.id) ? [{ user_id: me.id, display_name: me.display_name ?? "", email: me.email ?? "" }] : [];
  return { ...peopleOf([...members, ...own]), ready: !org.loading, failed: org.error !== null };
}
