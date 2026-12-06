/* Business details shown on the legal pages, the site footer and emails. Set them with environment variables on the
   web project (NEXT_PUBLIC_*). A detail left empty is simply not shown; nothing here is invented. */
export const BUSINESS = {
  product: "HexaIQ",
  operator: process.env.NEXT_PUBLIC_BUSINESS_NAME || "Team GSVS, Hexaware Technologies",
  address: process.env.NEXT_PUBLIC_BUSINESS_ADDRESS || "",
  email: process.env.NEXT_PUBLIC_CONTACT_EMAIL || "",
  grievanceOfficer: process.env.NEXT_PUBLIC_GRIEVANCE_OFFICER || "",
  gstin: process.env.NEXT_PUBLIC_GSTIN || "",
  jurisdiction: process.env.NEXT_PUBLIC_JURISDICTION || "India",
  updated: "7 December 2026",
};
