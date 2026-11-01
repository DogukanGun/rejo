import { redirect } from "next/navigation";

export default async function EntityRedirect({ params }: { params: Promise<{ id: string }> }) {
  redirect(`/companies/${(await params).id}`);
}
