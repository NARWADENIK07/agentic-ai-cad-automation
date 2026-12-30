import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChipButton } from "../../components/ui/Chip";
import { useProjects } from "../../stores/projects";
import { Composer } from "../chat/Composer";

const SUGGESTIONS = ["Create a mounting plate", "Open a STEP file", "Change a hole diameter"] as const;

/** Empty state: serif greeting, composer, three suggestion chips (DESIGN_SYSTEM section 4). A chip fills the composer; "Open a STEP file" opens the import. */
export function Home() {
  const [seed, setSeed] = useState({ text: "", n: 0 });
  const navigate = useNavigate();
  const choose = (s: (typeof SUGGESTIONS)[number]) => {
    if (s === "Open a STEP file") void useProjects.getState().importPath().then((to) => navigate(to));
    else setSeed((v) => ({ text: s, n: v.n + 1 }));
  };
  return (
    <div className="convo">
      <h1 className="greeting">What are we designing today?</h1>
      <Composer key={seed.n} initial={seed.text} />
      <div className="suggestions" role="group" aria-label="Suggestions">
        {SUGGESTIONS.map((s) => (
          <ChipButton key={s} onClick={() => choose(s)}>{s}</ChipButton>
        ))}
      </div>
    </div>
  );
}
