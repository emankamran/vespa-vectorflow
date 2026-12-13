import { describe, expect, it } from "vitest";
import { snippetToHtml, snippetToText } from "./snippet";

describe("snippet rendering", () => {
  it("converts hi markers to mark tags", () => {
    expect(snippetToHtml("hello <hi>world</hi>")).toBe(
      "hello <mark>world</mark>",
    );
  });

  it("escapes untrusted HTML content", () => {
    const html = snippetToHtml('<hi>ok</hi><script>alert(1)</script>');
    expect(html).toContain("&lt;script&gt;");
    expect(html).not.toContain("<script");
    expect(html).toContain("<mark>ok</mark>");
  });

  it("escapes entities without double-escaping markers", () => {
    expect(snippetToHtml("a & b <hi>c</hi>")).toBe("a &amp; b <mark>c</mark>");
  });

  it("plain text variant strips markers", () => {
    expect(snippetToText("hello <hi>world</hi>!")).toBe("hello world!");
  });
});
