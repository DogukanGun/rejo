"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { EditorContent, useEditor, type Editor } from "@tiptap/react";
import { Extension, mergeAttributes, Node } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import Collaboration from "@tiptap/extension-collaboration";
import CollaborationCaret from "@tiptap/extension-collaboration-caret";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import { absolutePositionToRelativePosition, relativePositionToAbsolutePosition, ySyncPluginKey } from "@tiptap/y-tiptap";
import { HocuspocusProvider } from "@hocuspocus/provider";
import * as Y from "yjs";
import { capi } from "@/lib/api";
import { thesisExtensions } from "@/lib/thesis-doc/schema";
import { Button, Loader } from "@/components/ui";
import { CommentRail } from "@/components/doc/CommentRail";

const COLORS = ["#d4401c", "#1f6f5c", "#3b5ba5", "#8a5a00", "#7b3fa0", "#2f7d32", "#b23a6b"];
const colorFor = (id: number) => COLORS[Math.abs(id) % COLORS.length];
const commentsKey = new PluginKey("comments");

/** Highlights each open comment thread's passage. Anchors are Yjs relative positions, so they follow the text. */
function commentHighlights(ydoc: Y.Doc, threads: { current: any[] }, active: { current: string | null }) {
  const build = (state: any) => {
    const ys = ySyncPluginKey.getState(state);
    if (!ys?.binding) return DecorationSet.empty;
    const decos: Decoration[] = [];
    for (const t of threads.current) {
      if (t.resolved_at || !t.anchor?.from || !t.anchor?.to) continue;
      try {
        const from = relativePositionToAbsolutePosition(ydoc, ys.type, Y.createRelativePositionFromJSON(t.anchor.from), ys.binding.mapping);
        const to = relativePositionToAbsolutePosition(ydoc, ys.type, Y.createRelativePositionFromJSON(t.anchor.to), ys.binding.mapping);
        if (from != null && to != null && to > from)
          decos.push(Decoration.inline(from, to, { class: `doc-comment${active.current === t.thread_id ? " is-active" : ""}`, "data-thread": t.thread_id }));
      } catch { /* the passage was deleted: the thread stays in the rail */ }
    }
    return DecorationSet.create(state.doc, decos);
  };
  return Extension.create({
    name: "commentHighlights",
    addProseMirrorPlugins() {
      return [new Plugin({
        key: commentsKey,
        state: { init: () => DecorationSet.empty, apply: (tr, old, _o, ns) => (tr.getMeta(commentsKey) || tr.docChanged ? build(ns) : old.map(tr.mapping, tr.doc)) },
        props: { decorations: (st) => commentsKey.getState(st) },
      })];
    },
  });
}

/** The thesis document, edited together in real time. Viewers read, select and comment; editors also write and publish. */
export function ThesisEditor({ thesisId, onOpen }: { thesisId: number; onOpen: (ref: string) => void }) {
  const router = useRouter();
  const [meta, setMeta] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { capi(`/theses/${thesisId}/doc`).then(setMeta).catch((e) => setErr(String(e))); }, [thesisId]);
  if (err) return <p className="text-sm text-muted">The document is not available: {err}</p>;
  if (!meta) return <Loader />;
  return <Collab key={meta.doc} meta={meta} thesisId={thesisId} onOpen={onOpen} onPublished={(id) => router.push(`/theses/${id}?tab=changes`)} />;
}

function Collab({ meta, thesisId, onOpen, onPublished }: { meta: any; thesisId: number; onOpen: (r: string) => void; onPublished: (id: number) => void }) {
  const ydoc = useMemo(() => new Y.Doc(), []);
  const threads = useRef<any[]>([]);
  const active = useRef<string | null>(null);
  const [status, setStatus] = useState("connecting");
  const [people, setPeople] = useState<{ name: string; color: string }[]>([]);
  const [sel, setSel] = useState<{ from: number; to: number; text: string } | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const provider = useMemo(() => new HocuspocusProvider({
    url: meta.url, name: meta.doc, document: ydoc,
    token: async () => (await capi(`/theses/${thesisId}/doc`)).token,   // fresh on every (re)connect
    onStatus: ({ status }) => setStatus(status),
    onAuthenticationFailed: () => setStatus("not authorised"),
    onAwarenessChange: ({ states }) => setPeople(states.map((s: any) => s.user).filter(Boolean)),
  }), [meta.doc, meta.url, thesisId, ydoc]);
  useEffect(() => () => { provider.destroy(); ydoc.destroy(); }, [provider, ydoc]);

  const editor = useEditor({
    immediatelyRender: false,
    editable: !meta.readonly,
    extensions: [
      ...thesisExtensions({ Node, mergeAttributes, StarterKit }),
      Collaboration.configure({ document: ydoc }),
      CollaborationCaret.configure({ provider, user: { name: meta.user.name, color: colorFor(meta.user.id) } }),
      commentHighlights(ydoc, threads, active),
    ],
    editorProps: {
      attributes: { class: "doc-body reading" },
      handleClickOn: (_view, _pos, node, _np, event) => {
        if (node.type.name === "citation" && node.attrs.claimId) { onOpen(`claim:${node.attrs.claimId}`); return true; }
        const t = (event.target as HTMLElement)?.closest?.("[data-thread]");
        if (t) { active.current = t.getAttribute("data-thread"); refresh(); }
        return false;
      },
    },
    onSelectionUpdate: ({ editor: e }) => {
      const { from, to } = e.state.selection;
      setSel(to > from ? { from, to, text: e.state.doc.textBetween(from, to, " ").slice(0, 300) } : null);
    },
  }, [provider]);

  const refresh = () => { if (editor && !editor.isDestroyed) editor.view.dispatch(editor.state.tr.setMeta(commentsKey, true)); };
  useEffect(() => { provider.on("synced", refresh); return () => { provider.off("synced", refresh); }; }); // eslint-disable-line react-hooks/exhaustive-deps

  const anchorFor = (from: number, to: number) => {
    const ys = ySyncPluginKey.getState(editor!.state);
    if (!ys?.binding) return null;
    return { from: Y.relativePositionToJSON(absolutePositionToRelativePosition(from, ys.type, ys.binding.mapping)),
             to: Y.relativePositionToJSON(absolutePositionToRelativePosition(to, ys.type, ys.binding.mapping)) };
  };
  const publish = async () => {
    const note = window.prompt("What changed in this version? (for the record)") ?? "";
    setPublishing(true); setMsg(null);
    try {
      await new Promise((r) => setTimeout(r, 2500));   // let the collab server store the last keystrokes
      const r = await capi(`/theses/${thesisId}/publish-doc`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ note }) });
      onPublished(r.thesis_id);
    } catch (e) { setMsg(String(e)); } finally { setPublishing(false); }
  };

  return (
    <div className="grid gap-8 xl:grid-cols-[minmax(0,920px)_320px]">
      <div className="min-w-0">
        <div className="mb-3 flex flex-wrap items-center gap-1.5 border-y border-line py-1.5 text-xs">
          {!meta.readonly && editor && <Toolbar editor={editor} />}
          <span className="ml-auto flex items-center gap-2">
            <span className={`h-2 w-2 rounded-full ${status === "connected" ? "bg-up" : "bg-[var(--warn)]"}`} title={status} />
            {people.map((p, i) => <span key={i} className="rounded-sm px-1.5 py-0.5 text-[10px] font-[650] text-white" style={{ background: p.color }}>{p.name}</span>)}
            {meta.readonly ? <span className="text-muted">Read-only · you can comment</span>
              : <Button kind="primary" onClick={publish} disabled={publishing}>{publishing ? "Publishing…" : "Publish as new version"}</Button>}
          </span>
        </div>
        {msg && <p className="mb-2 text-xs text-down">{msg}</p>}
        <EditorContent editor={editor} />
        <p className="mt-6 text-2xs text-muted">Live document shared with your company. Publishing turns its claim, outcome, pillars, kill facts and citations into a new version that a colleague approves; the evidence engine then works from it.</p>
      </div>
      <CommentRail thesisId={thesisId} selection={sel} anchorFor={anchorFor} threadsRef={threads} activeRef={active} onChange={refresh}
        onFocusThread={(id) => { active.current = id; refresh(); }} />
    </div>
  );
}

function Toolbar({ editor }: { editor: Editor }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any[] | null>(null);
  const b = (label: string, on: () => void, activeName?: string, attrs?: any) => (
    <button key={label} onMouseDown={(e) => { e.preventDefault(); on(); }}
      className={`rounded-sm border px-2 py-1 ${activeName && editor.isActive(activeName, attrs) ? "border-fg bg-fg text-bg" : "border-line-2 hover:border-fg"}`}>{label}</button>);
  const insertBlock = (type: string, attrs: any, text: string) =>
    editor.chain().focus().insertContent({ type, attrs, content: [{ type: "text", text }] }).run();
  const search = async (v: string) => { setQ(v); if (v.trim().length < 3) { setHits(null); return; } setHits((await capi(`/search?q=${encodeURIComponent(v)}`)).claims ?? []); };
  return (<>
    {b("B", () => editor.chain().focus().toggleBold().run(), "bold")}
    {b("I", () => editor.chain().focus().toggleItalic().run(), "italic")}
    {b("H2", () => editor.chain().focus().toggleHeading({ level: 2 }).run(), "heading", { level: 2 })}
    {b("• List", () => editor.chain().focus().toggleBulletList().run(), "bulletList")}
    <span className="mx-1 h-4 w-px bg-line-2" />
    {b("+ Pillar", () => insertBlock("pillar", { p: 0.5 }, "New assumption that must hold"))}
    {b("+ Kill fact", () => insertBlock("killFact", { effect: "kill_risk" }, "What would prove this wrong"))}
    {b("+ Outcome", () => insertBlock("outcome", { by: null }, "Resolves YES if …"))}
    <span className="relative">
      <input value={q} onChange={(e) => search(e.target.value)} placeholder="Cite evidence…" className="h-7 w-44 rounded-sm border border-line-2 bg-panel px-2" />
      {hits && (
        <div className="absolute left-0 top-8 z-30 max-h-72 w-[420px] overflow-auto border border-line-2 bg-panel p-1 shadow-lg">
          {!hits.length ? <p className="p-2 text-muted">No claims match.</p> : hits.map((c) => (
            <button key={c.id} onMouseDown={(e) => { e.preventDefault(); editor.chain().focus().insertContent([{ type: "citation", attrs: { claimId: c.id } }, { type: "text", text: " " }]).run(); setHits(null); setQ(""); }}
              className="block w-full px-2 py-1.5 text-left hover:bg-hover"><span className="receipt mr-1">C{c.id}</span>{c.text}
              <span className="block text-2xs text-muted">{c.name} · {String(c.as_of).slice(0, 10)}</span></button>))}
        </div>)}
    </span>
    {editor.isActive("pillar") && (
      <label className="ml-1 flex items-center gap-1 text-2xs">p
        <input type="number" min={0.02} max={0.98} step={0.01} value={editor.getAttributes("pillar").p ?? 0.5}
          onChange={(e) => editor.chain().focus().updateAttributes("pillar", { p: Number(e.target.value) }).run()}
          className="h-6 w-16 rounded-sm border border-line-2 bg-panel px-1" /></label>)}
    {editor.isActive("killFact") && (
      <select value={editor.getAttributes("killFact").effect ?? "kill_risk"} onChange={(e) => editor.chain().focus().updateAttributes("killFact", { effect: e.target.value }).run()}
        className="ml-1 h-6 rounded-sm border border-line-2 bg-panel text-2xs"><option value="kill_risk">kill risk</option><option value="revise">revise</option><option value="strengthen">strengthen</option></select>)}
    {editor.isActive("outcome") && (
      <input type="date" value={editor.getAttributes("outcome").by ?? ""} onChange={(e) => editor.chain().focus().updateAttributes("outcome", { by: e.target.value || null }).run()}
        className="ml-1 h-6 rounded-sm border border-line-2 bg-panel text-2xs" />)}
  </>);
}
