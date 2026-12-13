import type { Metadata } from "next";

import { ContactEmail } from "@/components/marketing/contact-email";
import { LegalPage } from "@/components/marketing/legal-page";

export const metadata: Metadata = { title: "Terms of Service" };

export default function TermsPage() {
  return (
    <LegalPage
      title="Terms of Service"
      updated="13 December 2026"
      sections={[
        {
          heading: "1. About",
          body: [
            "Cognexa is a free educational project by team CSE27-125 at Graphic Era Hill University. By using it you agree to these terms.",
          ],
        },
        {
          heading: "2. Use",
          body: [
            "Use Cognexa for learning. Do not misuse it: no attempts to break, overload or probe the service, bypass limits, access other users' data, or submit unlawful or abusive content.",
          ],
        },
        {
          heading: "3. Accounts",
          body: [
            "You are responsible for activity on your account. Provide accurate information and sign in only with your own account.",
          ],
        },
        {
          heading: "4. AI answers",
          body: [
            "Tutor answers are generated with AI and course notes and can contain mistakes. Verify important material against textbooks and your instructor. Cognexa is not a substitute for your course.",
          ],
        },
        {
          heading: "5. Availability",
          body: [
            "This is a student project running on free hosting. It may be slow, change, or be unavailable at any time, and we give no guarantee of uptime.",
          ],
        },
        {
          heading: "6. Research",
          body: [
            "If you take part in the research study, you will be asked for consent separately. Using Cognexa does not by itself enrol you.",
          ],
        },
        {
          heading: "7. Intellectual property",
          body: [
            "Course notes are summaries written by the team. Cognexa's code and content remain with the team. Do not copy the service for commercial use.",
          ],
        },
        {
          heading: "8. Disclaimer and liability",
          body: [
            "The service is provided as is, without warranties. To the extent allowed by law, the team is not liable for losses from using it.",
          ],
        },
        {
          heading: "9. Changes and ending",
          body: [
            "We may change these terms or end the service. Continued use means you accept the changes.",
          ],
        },
        {
          heading: "10. Contact",
          body: [
            <>
              <ContactEmail />.
            </>,
          ],
        },
      ]}
    />
  );
}
