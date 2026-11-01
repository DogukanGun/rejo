/** rejo collab server: real-time co-editing of thesis documents (Hocuspocus + Yjs), stored in rejo's Postgres.
 *
 *  auth   every connection carries a 10-minute token signed by the API (HMAC-SHA256, see rejo/docs/tokens.py): who,
 *         which company, which document, read-only or not. Unsigned, expired, or another document's token: refused.
 *         The document's company in the database must match the token's company.
 *  load   thesis_docs.ydoc (Yjs state); a document never edited yet starts from the seed JSON the API wrote.
 *  store  debounced: the Yjs state plus its ProseMirror JSON (which publishing reads) back into thesis_docs.
 *
 *  Env: DATABASE_URL, COLLAB_SECRET (or SECRET_KEY to derive it the way the API does), COLLAB_PORT, COLLAB_HOST. */
import crypto from "node:crypto";
import { Server } from "@hocuspocus/server";
import { getSchema, mergeAttributes, Node } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import { prosemirrorJSONToYDoc, yDocToProsemirrorJSON } from "@tiptap/y-tiptap";
import pg from "pg";
import * as Y from "yjs";
import { thesisExtensions } from "../../web/lib/thesis-doc/schema";

const FIELD = "default"; // the Yjs fragment the Collaboration extension edits
const schema = getSchema(thesisExtensions({ Node, mergeAttributes, StarterKit }, { history: true }));
const pool = new pg.Pool({ connectionString: (process.env.DATABASE_URL ?? "").replace("+asyncpg", ""), max: 4 });

export function secret(): Buffer {
  if (process.env.COLLAB_SECRET) return Buffer.from(process.env.COLLAB_SECRET);
  return crypto.createHmac("sha256", process.env.SECRET_KEY ?? "dev-only-change-me").update("rejo-collab").digest();
}

const b64 = (b: Buffer) => b.toString("base64url");

export type Claims = { u: number; n: string; o: number | null; d: string; ro: boolean; exp: number };

/** The same check as rejo.docs.tokens.verify. */
export function verify(token: string, doc: string, now = Date.now() / 1000): Claims | null {
  const [body, sig] = (token ?? "").split(".");
  if (!body || !sig) return null;
  const want = b64(crypto.createHmac("sha256", secret()).update(body).digest());
  const a = Buffer.from(sig), b = Buffer.from(want);
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) return null;
  let p: Claims;
  try { p = JSON.parse(Buffer.from(body, "base64url").toString("utf8")); } catch { return null; }
  if (p.d !== doc || !(p.exp > now)) return null;
  return p;
}

const lineage = (name: string) => {
  const m = /^thesis-(\d+)$/.exec(name);
  if (!m) throw new Error("unknown document");
  return Number(m[1]);
};

export function createServer(port = Number(process.env.COLLAB_PORT ?? 1234), address = process.env.COLLAB_HOST ?? "127.0.0.1") {
  return new Server({
    port, address, quiet: true, debounce: 2000, maxDebounce: 10000,
    async onAuthenticate({ token, documentName, connectionConfig }) {
      const c = verify(token, documentName);
      if (!c) throw new Error("not authorised");
      const r = await pool.query("SELECT org_id FROM thesis_docs WHERE lineage_id = $1", [lineage(documentName)]);
      if (!r.rowCount || (r.rows[0].org_id ?? null) !== (c.o ?? null)) throw new Error("not authorised");
      connectionConfig.readOnly = !!c.ro;
      return { user: { id: c.u, name: c.n } };
    },
    async onLoadDocument({ document, documentName }) {
      const r = await pool.query("SELECT ydoc, json FROM thesis_docs WHERE lineage_id = $1", [lineage(documentName)]);
      const row = r.rows[0];
      if (row?.ydoc) Y.applyUpdate(document, new Uint8Array(row.ydoc));
      else if (row?.json) Y.applyUpdate(document, Y.encodeStateAsUpdate(prosemirrorJSONToYDoc(schema, row.json, FIELD)));
      return document;
    },
    async onStoreDocument({ document, documentName, lastContext }) {
      const json = yDocToProsemirrorJSON(document, FIELD);
      await pool.query("UPDATE thesis_docs SET ydoc = $1, json = $2, updated_at = now(), updated_by = $3 WHERE lineage_id = $4",
        [Buffer.from(Y.encodeStateAsUpdate(document)), json, lastContext?.user?.id ?? null, lineage(documentName)]);
    },
  });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const s = createServer();
  await s.listen();
  console.log(`rejo collab listening on ${s.address.address}:${s.address.port}`);
}
