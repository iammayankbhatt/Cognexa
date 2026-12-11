import type { Metadata } from "next";

import { AiProviders } from "@/components/admin/ai-providers";
import { AdminGate } from "@/components/app/admin-gate";

export const metadata: Metadata = { title: "AI providers" };

// Client page behind AdminGate (see admin/users/page.tsx): opt out of instant-navigation checks.
export const instant = false;

export default function AdminProvidersPage() {
  return (
    <AdminGate minimum="admin">
      <AiProviders />
    </AdminGate>
  );
}
