import { ImageResponse } from "next/og";

export const OG_SIZE = { width: 1200, height: 630 };

/** Shared Open Graph card: paper background, ink headline, vermilion mark. System serif (no font fetch at build). */
export function ogCard(kicker: string, title: string, sub?: string) {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "space-between",
        background: "#f6f1e7", padding: "64px 72px", fontFamily: "Georgia, serif", color: "#161412" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <div style={{ width: 52, height: 52, background: "#d4401c", color: "#fff", fontSize: 40, display: "flex", alignItems: "center", justifyContent: "center" }}>r</div>
          <div style={{ fontSize: 44 }}>rejo</div>
          <div style={{ marginLeft: "auto", fontSize: 22, letterSpacing: 4, textTransform: "uppercase", color: "#a8300f", fontFamily: "sans-serif", fontWeight: 700 }}>{kicker}</div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", borderTop: "4px solid #161412", paddingTop: 28 }}>
          <div style={{ fontSize: title.length > 70 ? 54 : 66, lineHeight: 1.08 }}>{title}</div>
          {sub ? <div style={{ fontSize: 28, color: "#4a443c", marginTop: 20, fontFamily: "sans-serif" }}>{sub}</div> : null}
        </div>
        <div style={{ fontSize: 22, color: "#7a7266", fontFamily: "sans-serif" }}>investrejo.com · Follow every link.</div>
      </div>
    ),
    OG_SIZE,
  );
}
