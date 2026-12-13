import type { Metadata } from "next";

import { ContactEmail } from "@/components/marketing/contact-email";
import { LegalPage } from "@/components/marketing/legal-page";

export const metadata: Metadata = { title: "Privacy Policy" };

export default function PrivacyPage() {
  return (
    <LegalPage
      title="Privacy Policy"
      updated="13 December 2026"
      intro="Cognexa is a student project built at Graphic Era Hill University, Dehradun, by team CSE27-125 (Ansh Karki, Mayank Bhatt, Divyanshi Kaushik, Harshita Pant) under the guidance of Mr. Akash Chauhan. It is a tutoring system for data structures and algorithms and is also used for academic research."
      sections={[
        {
          heading: "1. What we collect",
          body: [
            "Account data: your email address, and your name and profile picture if you sign in with Google. Learning data: the questions you ask the tutor, your answers to practice questions, your mastery scores per topic, and timestamps of activity. Technical data: basic server logs such as request time and error information. We do not collect payment information, contacts or precise location.",
          ],
        },
        {
          heading: "2. How we use it",
          body: [
            "To sign you in, run the tutor, adapt practice questions to your level, and show your progress. With your consent, de-identified learning data may be used in research and reported only in aggregate, for example in a research paper. We do not sell your data and do not show ads.",
          ],
        },
        {
          heading: "3. Google sign-in",
          body: [
            "We receive only your email address, name and profile picture from Google. We do not access your Google Drive, Gmail, contacts or any other Google data.",
          ],
        },
        {
          heading: "4. Third-party services",
          body: [
            "Your data is processed by: Supabase (authentication and database), Neo4j AuraDB (topic knowledge graph, no personal data), Render (API hosting), Vercel (website hosting), and AI providers Groq and Google Gemini or a local model, which receive your tutor questions and relevant course notes to generate answers. Please do not enter personal or sensitive information in tutor questions.",
          ],
        },
        {
          heading: "5. Retention and deletion",
          body: [
            <>
              We keep your data while your account exists. To delete your account and data, email{" "}
              <ContactEmail /> and we will remove it within 30 days. Aggregated, de-identified
              research results may remain.
            </>,
          ],
        },
        {
          heading: "6. Security",
          body: [
            "Data is sent over HTTPS and stored with access controls. No system is perfectly secure.",
          ],
        },
        {
          heading: "7. Children",
          body: [
            "Cognexa is intended for university students and is not directed at children under 13.",
          ],
        },
        {
          heading: "8. Changes",
          body: ["We may update this policy and will change the date above."],
        },
        {
          heading: "9. Contact",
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
