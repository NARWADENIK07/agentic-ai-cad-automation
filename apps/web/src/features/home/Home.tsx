import { useState } from "react";
import { ChipButton } from "../../components/ui/Chip";
import { Composer } from "../chat/Composer";

const SUGGESTIONS = ["Create a mounting plate", "Open a STEP file", "Change a hole diameter"];

/** Empty state: serif greeting, composer, three suggestion chips (DESIGN_SYSTEM section 4). A chip fills the composer. */
export function Home() {
  const [seed, setSeed] = useState({ text: "", n: 0 });
  return (
    <div className="convo">
      <h1 className="greeting">What are we designing today?</h1>
      <Composer key={seed.n} initial={seed.text} />
      <div className="suggestions" role="group" aria-label="Suggestions">
        {SUGGESTIONS.map((s) => (
          <ChipButton key={s} onClick={() => setSeed((v) => ({ text: s, n: v.n + 1 }))}>{s}</ChipButton>
        ))}
      </div>
    </div>
  );
}
