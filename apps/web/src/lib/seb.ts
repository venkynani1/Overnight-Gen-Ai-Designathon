/** True inside Safe Exam Browser: its user agent ends in "SEB/<version>", and recent versions expose window.SafeExamBrowser. */
export function inSeb(): boolean {
  if (typeof navigator === "undefined") return false;
  return /\bSEB\//.test(navigator.userAgent) || typeof (window as any).SafeExamBrowser !== "undefined";
}
