/* Business details shown on the legal pages, the site footer and emails. Override any of them with environment
   variables on the web project (NEXT_PUBLIC_*). DEMO marks the placeholder contact details used until real ones are
   supplied; the pages say so openly. No tax registration number is shown until a real one exists. */
const env = (k: string) => process.env[k] || "";
export const BUSINESS = {
  product: "HexaIQ",
  operator: env("NEXT_PUBLIC_BUSINESS_NAME") || "HexaIQ",
  address: env("NEXT_PUBLIC_BUSINESS_ADDRESS") || "Demo address: 1 Example Street, Chennai, Tamil Nadu, India",
  email: env("NEXT_PUBLIC_CONTACT_EMAIL") || "privacy@hexaiq.example",
  grievanceOfficer: env("NEXT_PUBLIC_GRIEVANCE_OFFICER") || "Demo grievance officer, grievance@hexaiq.example",
  gstin: env("NEXT_PUBLIC_GSTIN"),
  jurisdiction: env("NEXT_PUBLIC_JURISDICTION") || "India",
  demo: !env("NEXT_PUBLIC_CONTACT_EMAIL"),
  updated: "7 December 2026",
};
