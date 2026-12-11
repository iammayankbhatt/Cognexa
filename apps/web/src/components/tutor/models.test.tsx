import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LocalModelBadge } from "@/components/tutor/local-model-badge";
import { WhyPanel } from "@/components/tutor/why-panel";
import type { ChatMessage, RetrievalTrace } from "@/lib/tutor/types";

const apiMock = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: apiMock,
}));

function wrap(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

const trace: RetrievalTrace = {
  version: 1,
  mode: "plain_rag",
  question: "Why does my recursive function crash?",
  is_on_topic: true,
  intent: "debug",
  classification_path: "none",
  matched: [],
  fallback: null,
  depth: 0,
  concepts: [],
  controller: [],
  diagnostic: null,
  diagnostic_reply: null,
  chunks: [],
  budget_tokens: 3000,
  used_tokens: 0,
  timings_ms: {},
  cached: false,
  truncated: false,
  citations: [],
  followups: [],
};

const message: ChatMessage = {
  id: "m1",
  role: "assistant",
  content: "The call stack overflows.",
  mode: "plain_rag",
  status: "done",
  trace,
  followups: [],
  feedback: null,
  diagnostic: false,
  truncated: false,
  cached: false,
};

describe("model calls in Why this answer", () => {
  it("lists the provider and model of every call, marking fallback and cache", () => {
    const call = { tokens_in: 900, tokens_out: 120, latency_ms: 2500 };
    wrap(
      <WhyPanel
        message={{
          ...message,
          trace: {
            ...trace,
            calls: [
              {
                ...call,
                role: "classifier",
                provider: "ollama",
                model: "local-chat",
                fallback: false,
                cached: false,
              },
              {
                ...call,
                role: "controller",
                provider: "groq",
                model: "llama-small",
                fallback: true,
                cached: false,
              },
              {
                ...call,
                role: "answer",
                provider: "ollama",
                model: "local-chat",
                fallback: false,
                cached: true,
              },
            ],
          },
        }}
      />,
    );
    const items = within(screen.getByRole("list", { name: "Model calls" })).getAllByRole(
      "listitem",
    );
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent("ollama / local-chat");
    expect(items[0]).toHaveTextContent("2.5 s · 900 / 120 tok");
    expect(items[1]).toHaveTextContent("groq / llama-small (fallback)");
    expect(items[2]).toHaveTextContent("from cache");
  });

  it("still renders answers saved before calls were recorded", () => {
    wrap(<WhyPanel message={message} />);
    expect(screen.queryByRole("list", { name: "Model calls" })).not.toBeInTheDocument();
    expect(screen.getByText("Provider")).toBeInTheDocument();
  });
});

describe("LocalModelBadge", () => {
  beforeEach(() => apiMock.mockReset());

  it("appears when the active chat model is local", async () => {
    apiMock.mockResolvedValue({ provider: "ollama", model: "local-chat", local: true });
    wrap(<LocalModelBadge />);
    expect(await screen.findByText("Local model")).toBeInTheDocument();
    expect(apiMock).toHaveBeenCalledWith("/tutor/model");
  });

  it("stays hidden for a hosted provider", async () => {
    apiMock.mockResolvedValue({ provider: "groq", model: "llama-large", local: false });
    wrap(<LocalModelBadge />);
    await vi.waitFor(() => expect(apiMock).toHaveBeenCalled());
    expect(screen.queryByText("Local model")).not.toBeInTheDocument();
  });
});
