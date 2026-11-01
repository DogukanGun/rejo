import type { Metadata } from "next";
import { Doc } from "@/components/Doc";

export const metadata: Metadata = {
  title: "Security and data handling",
  description: "How rejo protects your account and your positions: invite-only access, private books, encryption in transit, EU hosting, no third-party trackers, and receipts for every number.",
  alternates: { canonical: "/security/" },
};

export default function Security() {
  return (
    <Doc kicker="Security" title="Your book stays yours.">
      <h2>Access</h2>
      <ul>
        <li>Invite-only. Every account is approved by us; sign-in is by single-use, time-limited email links. No passwords to leak.</li>
        <li>Sessions are bound to secure, HTTP-only cookies on app.investrejo.com. The research API is not reachable from the internet; only the application server talks to it.</li>
      </ul>
      <h2>Your positions</h2>
      <ul>
        <li>Positions you enter in Book X-ray are visible only to your account. They are not shared with other users, not used to train models, and not written to logs.</li>
        <li>You can delete your positions, or your account and all its data, at any time.</li>
      </ul>
      <h2>Infrastructure</h2>
      <ul>
        <li>Hosted on a dedicated server in the European Union. All traffic is encrypted with TLS; HSTS is enforced.</li>
        <li>Nightly encrypted backups with seven-day retention.</li>
        <li>This website uses no cookies and no third-party trackers; page views are counted on our own server without identifiers.</li>
      </ul>
      <h2>Research integrity</h2>
      <ul>
        <li>Every claim keeps its verbatim quote and source link. Supplier relationships are marked verified only when we opened the source page ourselves.</li>
        <li>We do not bypass access controls on third-party websites. Where a site refuses automated access, the relationship is shown as cited, not verified.</li>
        <li>We publish the calibration and track record of our own methods, including results that did not work.</li>
      </ul>
      <h2>Contact</h2>
      <p>Security questions or reports: <a href="mailto:security@investrejo.com">security@investrejo.com</a>.</p>
    </Doc>
  );
}
