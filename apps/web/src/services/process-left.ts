/** D-088, 9a: what a cancelled job says when FreeCAD could not be closed. The text comes from the server; null in every other case. */
export const processLeftText = (payload: Record<string, unknown>): string | null =>
  payload.process_left === true && typeof payload.message === "string" ? payload.message : null;

/** The server's text for a timeout. An HTTP error has no reason (C11), so the wizard knows this case by its text; a test compares both copies. */
export const PROCESS_LEFT_AFTER_TIMEOUT =
  "FreeCAD did not finish in time and could not be closed. It may still be running in the background. Nothing it still does will be used.";
