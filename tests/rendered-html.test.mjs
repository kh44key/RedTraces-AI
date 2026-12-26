import assert from "node:assert/strict";
import test from "node:test";
import handler from "../dist/server/index.js";

async function render() {
  const request = new Request("http://localhost/", {headers: {accept: "text/html"}});
  const response = await (typeof handler === "function" ? handler(request) : handler.fetch(request));
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type") ?? "", /^text\/html\b/i);
  return (await response.text()).replace(/<script\b[^>]*>.*?<\/script>/gs, "");
}

test("server renders the RedTraces workspace with responsive metadata", async () => {
  const html = await render();
  assert.match(html, /<title>RedTraces AI .*Threat Intelligence<\/title>/i);
  assert.match(html, /name="viewport"[^>]*width=device-width/);
  assert.doesNotMatch(html, /codex-preview|SkeletonPreview|Your site is taking shape/);
  assert.match(html, /Skip to content/);
});

test("analyst navigation is available before client data arrives", async () => {
  const html = await render();
  for (const label of ["Live signals", "IOC explorer", "Noise filtering", "Analyst queue", "Source correlation"]) {
    assert.ok(html.toLowerCase().includes(label.toLowerCase()), label);
  }
  assert.doesNotMatch(html, /postgresql\+asyncpg|SIEM_API_KEY|REDTRACES_DB_PASSWORD/);
});
