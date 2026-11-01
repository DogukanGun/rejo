import type { Metadata } from "next";
import { Doc } from "@/components/Doc";

export const metadata: Metadata = { title: "Impressum", description: "Impressum / legal notice for investrejo.com.", alternates: { canonical: "/impressum/" }, robots: { index: true, follow: true } };

// Angaben gemäß § 5 DDG.
export default function Impressum() {
  return (
    <Doc kicker="Rechtliches" title="Impressum">
      <h2>Angaben gemäß § 5 DDG</h2>
      <p>Rejo<br />Inhaber: Dogukan Gundogan<br />Thomas-Dehler-Straße 21<br />81737 München<br />Deutschland</p>
      <h2>Kontakt</h2>
      <p>E-Mail: <a href="mailto:hello@investrejo.com">hello@investrejo.com</a></p>
      <h2>Verantwortlich für den Inhalt nach § 18 Abs. 2 MStV</h2>
      <p>Dogukan Gundogan, Thomas-Dehler-Straße 21, 81737 München</p>
      <h2>Hinweis</h2>
      <p>Die Inhalte dieser Website dienen ausschließlich Informationszwecken und stellen keine Anlageberatung, Anlageempfehlung oder Aufforderung zum Kauf oder Verkauf von Finanzinstrumenten dar.</p>
      <h2>EU-Streitschlichtung</h2>
      <p>Wir sind nicht bereit oder verpflichtet, an Streitbeilegungsverfahren vor einer Verbraucherschlichtungsstelle teilzunehmen.</p>
    </Doc>
  );
}
