import { NextRequest } from "next/server";
import { describe, expect, it, vi } from "vitest";

const exchange = vi.fn();
vi.mock("@/lib/supabase/server", () => ({
  createSupabaseServer: async () => ({ auth: { exchangeCodeForSession: exchange } }),
}));

import { GET } from "./route";

const call = (qs: string) => GET(new NextRequest(`https://app.test/auth/callback${qs}`));

describe("auth callback", () => {
  it("says the link expired when Supabase reports otp_expired", async () => {
    const res = await call("?error=access_denied&error_code=otp_expired");
    expect(res.headers.get("location")).toBe("https://app.test/login?error=auth_link_expired");
  });
  it("reports a generic failure when there is no code", async () => {
    const res = await call("?next=/reset-password");
    expect(res.headers.get("location")).toBe("https://app.test/login?error=auth_callback_failed");
  });
  it("sends a failed exchange to the expired-link message", async () => {
    exchange.mockResolvedValueOnce({ error: new Error("bad") });
    const res = await call("?code=abc&next=/reset-password");
    expect(res.headers.get("location")).toBe("https://app.test/login?error=auth_link_expired");
  });
  it("continues to next after a good exchange", async () => {
    exchange.mockResolvedValueOnce({ error: null });
    const res = await call("?code=abc&next=/reset-password");
    expect(res.headers.get("location")).toBe("https://app.test/reset-password");
  });
});
