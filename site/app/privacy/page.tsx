import type { Metadata } from "next";
import { Doc } from "@/components/Doc";

export const metadata: Metadata = { title: "Privacy notice", description: "How rejo processes personal data on investrejo.com and app.investrejo.com (GDPR).", alternates: { canonical: "/privacy/" } };

export default function Privacy() {
  return (
    <Doc kicker="Privacy" title="Privacy notice">
      <p>This notice explains how personal data is processed on investrejo.com and app.investrejo.com under the EU General Data Protection Regulation (GDPR).</p>
      <h2>1. Controller</h2>
      <p>Rejo, Inhaber Dogukan Gundogan, Thomas-Dehler-Straße 21, 81737 München, Germany. E-mail: <a href="mailto:privacy@investrejo.com">privacy@investrejo.com</a>.</p>
      <h2>2. Visiting this website</h2>
      <p>When you open a page, our server processes your IP address, the requested page, time, referrer and browser type to deliver the page and keep it secure (Art. 6(1)(f) GDPR, our legitimate interest in operating a secure website). Server logs are deleted after 14 days. We count page views with a cookie-free method on our own server: only the page path and referring site are recorded, without identifiers. This website sets no cookies and uses no third-party tracking.</p>
      <h2>3. Requesting access</h2>
      <p>If you request access, we process your name, work email, firm, role and (optionally) assets under management to review your request and contact you (Art. 6(1)(b) GDPR, steps prior to a contract). If your request is declined or not pursued, we delete the data after 12 months.</p>
      <h2>4. Using the app</h2>
      <p>For approved users we process account data (name, email, firm, role), sign-in events, the settings you choose (coverage, watchlists) and positions you enter in Book X-ray, to provide the service (Art. 6(1)(b) GDPR). Positions are visible only to your account. We keep account data while your account is active and delete it within 30 days of closure, except where we must retain it by law.</p>
      <h2>5. Business outreach</h2>
      <p>We may contact investment firms about rejo. For this we use business information the firm itself publishes (firm name, the business contact address it lists, and the names and roles of its staff as published on its website, regulator registers or press), and public data about its disclosed holdings. The legal basis is our legitimate interest in direct marketing to businesses (Art. 6(1)(f) GDPR). We never guess personal email addresses, and in countries where business email needs prior consent we do not email at all. Each email links to a page prepared for the firm; on that page we record, without cookies, whether it was opened and how much of the video was watched, to judge interest. Every email has a one-click opt-out; after an opt-out we keep only the address on a suppression list so that we never write again. Other outreach data is deleted 12 months after the last contact. You can object at any time by replying, by the opt-out link, or at <a href="mailto:privacy@investrejo.com">privacy@investrejo.com</a>.</p>
      <h2>6. Processors</h2>
      <ul>
        <li><b>Hosting:</b> Microsoft Azure (Microsoft Ireland Operations Ltd.), server located in Sweden (EU).</li>
        <li><b>Email delivery:</b> Resend (Plus Five Five, Inc.), used to send sign-in links, service emails and business outreach emails. Transfers to the US are based on the EU-US Data Privacy Framework and/or Standard Contractual Clauses.</li>
        <li><b>AI processing:</b> research content (public documents about listed companies) is processed with a third-party language-model provider. Your positions and account data are not sent to it.</li>
      </ul>
      <h2>7. Your rights</h2>
      <p>You have the right to access, rectification, erasure, restriction of processing, data portability and to object to processing based on legitimate interests (Art. 15–21 GDPR). To exercise them, email <a href="mailto:privacy@investrejo.com">privacy@investrejo.com</a>. You also have the right to lodge a complaint with a supervisory authority, for example the authority of your federal state.</p>
      <h2>8. Security</h2>
      <p>All connections are encrypted with TLS. See our <a href="/security/">security page</a> for details.</p>
      <p>Last updated: 26 October 2026.</p>
    </Doc>
  );
}
