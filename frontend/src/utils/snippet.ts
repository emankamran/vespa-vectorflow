/**
 * Safe rendering of Vespa dynamic snippets.
 *
 * Snippets contain `<hi>...</hi>` markers around query matches. Document
 * content is untrusted (user uploads), so everything is HTML-escaped FIRST
 * and only the escaped `<hi>` markers are converted to <mark> tags — no raw
 * content ever reaches the DOM unescaped.
 */

export function snippetToHtml(snippet: string): string {
  const escaped = snippet
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
  return escaped
    .replace(/&lt;hi&gt;/g, "<mark>")
    .replace(/&lt;\/hi&gt;/g, "</mark>");
}

/** Plain-text version (markers removed) for places that must not use HTML. */
export function snippetToText(snippet: string): string {
  return snippet.replace(/<\/?hi>/g, "");
}
