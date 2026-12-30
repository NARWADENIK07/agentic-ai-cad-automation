/** Text that was typed but not sent (F59). In memory only, per person and conversation: it comes back when the person returns, and a reload clears it. */
import { create } from "zustand";

interface DraftState {
  texts: Record<string, string>;
  write: (key: string, text: string) => void;
  clear: () => void;
}

export const useDraft = create<DraftState>((set) => ({
  texts: {},
  write: (key, text) =>
    set((s) => {
      const { [key]: _old, ...rest } = s.texts;
      return { texts: text === "" ? rest : { ...rest, [key]: text } };
    }),
  clear: () => set({ texts: {} }),
}));
