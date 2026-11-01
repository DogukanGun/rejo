// Two editors on one document converge; the document is stored to Postgres; bad tokens are refused.
// Needs DATABASE_URL (a rejo database with the thesis_docs table). Uses lineage ids 900001+ and removes them after.
import assert from "node:assert/strict";
import crypto from "node:crypto";
import { test, after } from "node:test";
import { HocuspocusProvider } from "@hocuspocus/provider";
import pg from "pg";
import * as Y from "yjs";
import { createServer, secret } from "../dist/server.mjs";

const pool = new pg.Pool({ connectionString: process.env.DATABASE_URL.replace("+asyncpg", "") });
const PORT = 41234;
const server = createServer(PORT, "127.0.0.1");
await server.listen();
const LIN = 900001;
const seed = { type: "doc", content: [
  { type: "heading", attrs: { level: 1 }, content: [{ type: "text", text: "Test thesis" }] },
  { type: "pillar", attrs: { p: 0.6, metric: null }, content: [{ type: "text", text: "Demand holds" }] },
  { type: "paragraph", content: [{ type: "text", text: "See " }, { type: "citation", attrs: { claimId: 12 } }] }] };
await pool.query("DELETE FROM thesis_docs WHERE lineage_id >= 900001 AND lineage_id < 900100");
await pool.query("INSERT INTO thesis_docs (lineage_id, org_id, json) VALUES ($1, 1, $2)", [LIN, seed]);

function token({ doc = `thesis-${LIN}`, org = 1, ro = false, exp = Date.now() / 1000 + 600, key = secret() } = {}) {
  const body = Buffer.from(JSON.stringify({ u: 7, n: "T", o: org, d: doc, ro, exp })).toString("base64url");
  return `${body}.${crypto.createHmac("sha256", key).update(body).digest("base64url")}`;
}

function client(tok) {
  const doc = new Y.Doc();
  return new Promise((resolve) => {
    const p = new HocuspocusProvider({ url: `ws://127.0.0.1:${PORT}`, name: `thesis-${LIN}`, token: tok, document: doc,
      onSynced: () => resolve({ ok: true, p, doc }),
      onAuthenticationFailed: () => resolve({ ok: false, p, doc }) });
  });
}
const text = (doc) => doc.getXmlFragment("default").toString();
const close = (c) => c.p.destroy();

after(async () => {
  await pool.query("DELETE FROM thesis_docs WHERE lineage_id = $1", [LIN]);
  await server.destroy(); await pool.end();
});

test("seeded from JSON, two editors converge, stored to Postgres", async () => {
  const a = await client(token()), b = await client(token());
  assert.ok(a.ok && b.ok);
  assert.match(text(a.doc), /Demand holds/);
  const para = (d) => d.getXmlFragment("default").get(2);
  a.doc.transact(() => para(a.doc).insert(0, [new Y.XmlText("Alpha ")]));
  b.doc.transact(() => para(b.doc).insert(0, [new Y.XmlText("Beta ")]));
  await new Promise((r) => setTimeout(r, 800));
  assert.equal(text(a.doc), text(b.doc));
  assert.match(text(a.doc), /Alpha/); assert.match(text(a.doc), /Beta/);
  close(a); close(b);
  await new Promise((r) => setTimeout(r, 2600));   // debounce 2 s
  const row = (await pool.query("SELECT ydoc, json FROM thesis_docs WHERE lineage_id = $1", [LIN])).rows[0];
  assert.ok(row.ydoc && JSON.stringify(row.json).includes("Alpha") && JSON.stringify(row.json).includes("citation"));
});

test("forged, expired, wrong-document and wrong-company tokens are refused", async () => {
  for (const tok of [token({ key: Buffer.from("nope") }), token({ exp: Date.now() / 1000 - 5 }),
                     token({ doc: "thesis-900002" }), token({ org: 2 })]) {
    const c = await client(tok);
    assert.equal(c.ok, false);
    close(c);
  }
});

test("a read-only token cannot change the document", async () => {
  const v = await client(token({ ro: true }));
  const e = await client(token());
  const before = text(e.doc);
  v.doc.transact(() => v.doc.getXmlFragment("default").get(2).insert(0, [new Y.XmlText("VIEWER ")]));
  await new Promise((r) => setTimeout(r, 800));
  assert.equal(text(e.doc), before);
  close(v); close(e);
});
