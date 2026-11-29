import clsx from "clsx";

/** HexaIQ wordmark: hexagon mark + name. `light` for dark backgrounds. */
export function Logo({ light, size = "md", className }: { light?: boolean; size?: "sm" | "md" | "lg"; className?: string }) {
  const px = size === "lg" ? 40 : size === "sm" ? 26 : 32;
  return (
    <span className={clsx("inline-flex items-center gap-2.5", className)}>
      <svg width={px} height={px} viewBox="0 0 40 40" aria-hidden>
        <path d="M20 2.5 35.2 11.25v17.5L20 37.5 4.8 28.75v-17.5Z" fill={light ? "#ffffff" : "#0d2af2"} />
        <path d="M20 9.5 29.1 14.75v10.5L20 30.5l-9.1-5.25v-10.5Z" fill={light ? "#0d2af2" : "#d7f12c"} />
        <text x="20" y="24.2" textAnchor="middle" fontSize="10" fontWeight="800" fontFamily="Inter Variable, Arial, sans-serif" fill={light ? "#ffffff" : "#0a1a66"}>IQ</text>
      </svg>
      <span className={clsx("font-extrabold tracking-tight", size === "lg" ? "text-3xl" : size === "sm" ? "text-lg" : "text-xl", light ? "text-white" : "text-navy")}>
        Hexa<span className={light ? "text-lime" : "text-teal-700"}>IQ</span>
      </span>
    </span>
  );
}
