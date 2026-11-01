/** The thesis document schema, shared by the editor (web) and the collab server (collab/), which must agree on it
 *  exactly or Yjs updates would not map onto the same nodes. It is a factory: each side passes its own Tiptap
 *  instances, so the file itself imports only types and both bundles stay single-copy.
 *
 *  citation  inline atom: a claim from the evidence corpus (claimId), rendered as C123
 *  pillar    block with text: a sub-belief that must hold; attr p (probability), metric
 *  killFact  block with text: what would prove the thesis wrong; effect, metric, comparator, threshold
 *  outcome   block with text: "resolves YES if ..."; attr by (date)
 *  The section headings (Claim, Why, Pillars, ...) are ordinary headings; rejo/docs/publish.py reads them. */
import type { AnyExtension, Node as TNode, mergeAttributes as TMerge } from "@tiptap/core";

export type Kit = { Node: typeof TNode; mergeAttributes: typeof TMerge; StarterKit: AnyExtension };

export function thesisExtensions({ Node, mergeAttributes, StarterKit }: Kit, opts: { history?: boolean } = {}) {
  const Citation = Node.create({
    name: "citation",
    group: "inline",
    inline: true,
    atom: true,
    selectable: true,
    addAttributes() {
      return { claimId: { default: null, parseHTML: (el) => Number(el.getAttribute("data-claim")) || null,
        renderHTML: (a) => ({ "data-claim": a.claimId }) } };
    },
    parseHTML() { return [{ tag: "span[data-claim]" }]; },
    renderHTML({ node, HTMLAttributes }) {
      return ["span", mergeAttributes(HTMLAttributes, { class: "receipt doc-cite" }), `C${node.attrs.claimId}`];
    },
  });
  const block = (name: string, attrs: Record<string, any>, cls: string) => Node.create({
    name,
    group: "block",
    content: "inline*",
    defining: true,
    addAttributes() {
      return Object.fromEntries(Object.entries(attrs).map(([k, d]) => [k, {
        default: d, parseHTML: (el: HTMLElement) => { const v = el.getAttribute(`data-${k}`); return v == null ? d : typeof d === "number" ? Number(v) : v; },
        renderHTML: (a: any) => (a[k] == null ? {} : { [`data-${k}`]: a[k] }) }]));
    },
    parseHTML() { return [{ tag: `div[data-type="${name}"]` }]; },
    renderHTML({ HTMLAttributes }) { return ["div", mergeAttributes(HTMLAttributes, { "data-type": name, class: cls }), 0]; },
  });
  const Pillar = block("pillar", { p: 0.5, metric: null }, "doc-pillar");
  const KillFact = block("killFact", { effect: "kill_risk", metric: null, comparator: null, threshold: null }, "doc-kill");
  const Outcome = block("outcome", { by: null }, "doc-outcome");
  // Collaboration brings its own undo history; StarterKit's must be off when it is used.
  const kit = (StarterKit as any).configure({ undoRedo: opts.history ? undefined : false, link: { openOnClick: false } });
  return [kit, Citation, Pillar, KillFact, Outcome];
}
