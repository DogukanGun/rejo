import { api } from "@/lib/api-server";
import { BookView } from "./book-view";

export default async function BookPage() {
  return <BookView initial={await api("/book/xray?lens=all")} />;
}
