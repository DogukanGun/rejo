import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

/** Without a session cookie, everything except the login page and the auth endpoints goes to /login.
 * (The API checks the session itself; this only keeps signed-out visitors off app pages.) */
export function proxy(request: NextRequest) {
  if (process.env.AUTH_REQUIRED !== "true") return NextResponse.next();
  const { pathname, search } = request.nextUrl;
  if (pathname.startsWith("/login") || pathname.startsWith("/api/auth/") || pathname === "/api/health") return NextResponse.next();
  // Sales: a prospect's personal page, its video and its events/opt-out are public (the API checks the token).
  if (pathname.startsWith("/v/") || pathname.startsWith("/demo/") || pathname.startsWith("/api/outreach/p/")
      || pathname.startsWith("/api/outreach/u/")) return NextResponse.next();
  if (request.cookies.get("rejo_session")) return NextResponse.next();
  if (pathname.startsWith("/api/")) return NextResponse.json({ detail: "sign in required" }, { status: 401 });
  const url = request.nextUrl.clone();
  url.pathname = "/login";
  url.search = pathname === "/" ? "" : `?next=${encodeURIComponent(pathname + search)}`;
  return NextResponse.redirect(url);
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|robots.txt).*)"],
};
