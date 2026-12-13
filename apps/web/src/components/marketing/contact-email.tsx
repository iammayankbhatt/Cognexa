export const CONTACT_EMAIL = "divyanshikaushik10000@gmail.com";

export function ContactEmail() {
  return (
    <a
      href={`mailto:${CONTACT_EMAIL}`}
      className="text-accent underline underline-offset-4 hover:decoration-2"
    >
      {CONTACT_EMAIL}
    </a>
  );
}
