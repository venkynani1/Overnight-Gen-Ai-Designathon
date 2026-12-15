import { NextResponse, type NextRequest } from "next/server";

/* Inside Safe Exam Browser only the exam may open. SEB marks every request (its user agent ends in "SEB/<version>" and
   it sends the X-SafeExamBrowser-* key headers), so any page outside the candidate's own attempt (login, My
   assessments, admin) is sent back to the attempt, which shows the result page once it is submitted. */
const ALLOWED = [/^\/session\//, /^\/api\//, /^\/seb\//, /^\/_next\//, /^\/vision\//, /\.(svg|png|ico|jpg|webp|woff2?|js|css|map|wasm|tflite|task|json|bin|txt)$/];

function inSebRequest(req: NextRequest) {
  return /\bSEB\//.test(req.headers.get("user-agent") || "") || req.headers.has("x-safeexambrowser-configkeyhash") || req.headers.has("x-safeexambrowser-requesthash");
}

export function proxy(req: NextRequest) {
  if (!inSebRequest(req)) return NextResponse.next();
  const path = req.nextUrl.pathname;
  if (ALLOWED.some((r) => r.test(path))) return NextResponse.next();
  const sid = req.cookies.get("hexaiq_seb")?.value || "";
  const url = req.nextUrl.clone();
  url.search = "";
  url.pathname = /^[A-Za-z0-9_-]{6,64}$/.test(sid) ? `/session/${sid}` : "/seb/quit";
  return NextResponse.redirect(url);
}

export const config = { matcher: ["/((?!_next/static|_next/image|vision/).*)"] };
