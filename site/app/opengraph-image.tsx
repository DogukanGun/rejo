import { OG_SIZE, ogCard } from "@/lib/og";

export const dynamic = "force-static";
export const size = OG_SIZE;
export const contentType = "image/png";
export const alt = "rejo: follow every link. Supply-chain read-across and book x-ray for investors";

export default function Image() {
  return ogCard("Research desk", "When something happens at one company, see everything it reaches.", "Transmission Desk · Book X-ray · Supply webs with receipts");
}
