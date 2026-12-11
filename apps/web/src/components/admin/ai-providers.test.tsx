import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AiProviders } from "@/components/admin/ai-providers";
import { adminNavFor } from "@/components/app/nav";
import { ApiError } from "@/lib/api";
import type { Schemas } from "@/lib/api-contract";

const apiMock = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: apiMock,
}));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("sonner", () => ({ toast }));

type View = Schemas["ProvidersOut"];

const role = (
  name: Schemas["RoleOut"]["role"],
  provider: string,
  model: string,
): Schemas["RoleOut"] => ({
  role: name,
  provider,
  model,
  source: "env",
  default_provider: provider,
  default_model: model,
});

const view: View = {
  roles: [
    role("chat_primary", "groq", "llama-large"),
    role("chat_fallback", "gemini", "gemini-flash"),
    role("judge", "groq", "llama-large"),
    role("embedding", "gemini", "gemini-embed"),
  ],
  providers: [
    {
      id: "groq",
      label: "Groq",
      local: false,
      configured: true,
      reachable: true,
      reason: null,
      chat_models: ["llama-large"],
      embedding_models: [],
    },
    {
      id: "gemini",
      label: "Google Gemini",
      local: false,
      configured: false,
      reachable: false,
      reason: "GEMINI_API_KEY is not set.",
      chat_models: [],
      embedding_models: [],
    },
    {
      id: "ollama",
      label: "Ollama (local)",
      local: true,
      configured: true,
      reachable: true,
      reason: null,
      chat_models: ["local-chat"],
      embedding_models: ["local-embed"],
    },
  ],
  vector_spaces: [{ model: "gemini-embed", current: 120, total: 120 }],
  embedding_dim: 768,
};

function wrap() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AiProviders />
    </QueryClientProvider>,
  );
}

const card = (name: string) => within(screen.getByRole("region", { name }));

describe("AI providers page", () => {
  beforeEach(() => {
    apiMock.mockReset();
    toast.success.mockReset();
    toast.error.mockReset();
    apiMock.mockResolvedValue(view);
  });

  it("says why a provider cannot be used and does not let it be chosen", async () => {
    wrap();
    expect(await screen.findByText("GEMINI_API_KEY is not set.")).toBeInTheDocument();
    const primary = card("Chat: primary");
    expect(primary.getByRole("option", { name: "Google Gemini (unavailable)" })).toBeDisabled();
    expect(primary.getByRole("option", { name: "Ollama (local)" })).toBeEnabled();
    // The fallback is currently an unavailable provider: that is called out on its card.
    expect(card("Chat: fallback").getByRole("alert")).toHaveTextContent(
      "Google Gemini is unavailable",
    );
    // Groq has no embedding model, so it cannot be picked for embeddings.
    expect(
      card("Embeddings").getByRole("option", { name: "Groq (no suitable model)" }),
    ).toBeDisabled();
  });

  it("saves only the role that changed and shows that it now overrides the environment", async () => {
    const user = userEvent.setup();
    const saved: View = {
      ...view,
      roles: view.roles.map((r) =>
        r.role === "chat_primary"
          ? { ...r, provider: "ollama", model: "local-chat", source: "admin" }
          : r,
      ),
    };
    apiMock.mockImplementation((_path: string, options?: { method?: string }) =>
      Promise.resolve(options?.method === "PUT" ? saved : view),
    );
    wrap();
    await screen.findByText("GEMINI_API_KEY is not set.");
    const primary = card("Chat: primary");
    expect(primary.getByRole("button", { name: "Save" })).toBeDisabled();

    await user.selectOptions(primary.getByLabelText("Provider"), "ollama");
    expect(primary.getByLabelText("Model")).toHaveValue("local-chat");
    await user.click(primary.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(primary.getByText("Changed here")).toBeInTheDocument());
    expect(apiMock).toHaveBeenCalledWith("/admin/ai-providers", {
      method: "PUT",
      body: { chat_primary: { provider: "ollama", model: "local-chat" } },
    });

    await user.click(primary.getByRole("button", { name: "Use environment default" }));
    expect(apiMock).toHaveBeenCalledWith("/admin/ai-providers", {
      method: "PUT",
      body: { chat_primary: null },
    });
  });

  it("can switch the fallback off", async () => {
    const user = userEvent.setup();
    wrap();
    await screen.findByText("GEMINI_API_KEY is not set.");
    const fallback = card("Chat: fallback");
    await user.selectOptions(fallback.getByLabelText("Provider"), "none");
    expect(fallback.getByLabelText("Model")).toBeDisabled();
    await user.click(fallback.getByRole("button", { name: "Save" }));
    expect(apiMock).toHaveBeenCalledWith("/admin/ai-providers", {
      method: "PUT",
      body: { chat_fallback: { provider: "none", model: "" } },
    });
  });

  it("warns that an embedding model has no vectors yet and gives the command", async () => {
    const user = userEvent.setup();
    wrap();
    await screen.findByText("GEMINI_API_KEY is not set.");
    const embeddings = card("Embeddings");
    expect(embeddings.getByText(/all 120 chunks ready/)).toBeInTheDocument();
    await user.selectOptions(embeddings.getByLabelText("Provider"), "ollama");
    expect(embeddings.getByText(/No vectors from this model yet/)).toBeInTheDocument();
    expect(
      embeddings.getByText(/--embedding-provider ollama --embedding-model local-embed/),
    ).toBeInTheDocument();
  });

  it("shows the server's reason when a change is refused", async () => {
    const user = userEvent.setup();
    apiMock.mockImplementation((_path: string, options?: { method?: string }) =>
      options?.method === "PUT"
        ? Promise.reject(new ApiError(422, "provider_unavailable", "Ollama is not reachable."))
        : Promise.resolve(view),
    );
    wrap();
    await screen.findByText("GEMINI_API_KEY is not set.");
    const judge = card("Judge");
    await user.selectOptions(judge.getByLabelText("Provider"), "ollama");
    await user.click(judge.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("Could not save", {
        description: "Ollama is not reachable.",
      }),
    );
    expect(judge.getByText("Environment default")).toBeInTheDocument();
  });

  it("has an error state with a retry", async () => {
    apiMock.mockRejectedValue(new ApiError(500, "internal_error", "boom"));
    wrap();
    expect(await screen.findByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("is an admin-only menu item", () => {
    expect(adminNavFor("admin").map((i) => i.href)).toContain("/admin/providers");
    expect(adminNavFor("reviewer").map((i) => i.href)).not.toContain("/admin/providers");
  });
});
