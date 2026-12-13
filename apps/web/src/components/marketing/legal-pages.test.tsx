import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import PrivacyPage from "@/app/(marketing)/privacy/page";
import TermsPage from "@/app/(marketing)/terms/page";

import { CONTACT_EMAIL } from "./contact-email";

describe("legal pages", () => {
  it("renders the privacy policy with date and contact link", () => {
    render(<PrivacyPage />);
    expect(screen.getByRole("heading", { level: 1, name: "Privacy Policy" })).toBeInTheDocument();
    expect(screen.getByText(/Last updated 13 December 2026/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "4. Third-party services" })).toBeInTheDocument();
    for (const link of screen.getAllByRole("link", { name: CONTACT_EMAIL })) {
      expect(link).toHaveAttribute("href", `mailto:${CONTACT_EMAIL}`);
    }
  });

  it("renders the terms with all ten sections", () => {
    render(<TermsPage />);
    expect(screen.getByRole("heading", { level: 1, name: "Terms of Service" })).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(10);
    expect(screen.getByRole("link", { name: CONTACT_EMAIL })).toBeInTheDocument();
  });
});
