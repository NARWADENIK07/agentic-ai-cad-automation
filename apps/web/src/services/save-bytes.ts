/**
 * Saves bytes as a file on the user's computer. The type is always `application/octet-stream` and the link has
 * `download`, so the browser saves the file and never shows it: an SVG opened from a `blob:` address would run with
 * the app's own origin.
 */
export function saveBytes(bytes: ArrayBuffer, name: string): void {
  const href = URL.createObjectURL(new Blob([bytes], { type: "application/octet-stream" }));
  const link = document.createElement("a");
  link.href = href;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}
