/** Only same-origin relative paths are accepted as post-login destinations (prevents open redirects). */
export function safeNext(raw: string | null | undefined): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return "/overview";
  return raw;
}
