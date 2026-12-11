"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, HardDrive, Loader2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Field, fieldClass } from "@/components/admin/form-bits";
import { ErrorState } from "@/components/shared/error-state";
import { PageHeader } from "@/components/shared/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError } from "@/lib/api";
import type { Body, Schemas } from "@/lib/api-contract";

type View = Schemas["ProvidersOut"];
type RoleState = Schemas["RoleOut"];
type Role = RoleState["role"];
type Provider = Schemas["ProviderOut"];

export const AI_PROVIDERS_KEY = ["admin", "ai-providers"] as const;
const OFF = "none";

const ROLE_INFO: Record<Role, { title: string; help: string }> = {
  chat_primary: {
    title: "Chat: primary",
    help: "Classifies students' questions and writes the tutor's answers.",
  },
  chat_fallback: {
    title: "Chat: fallback",
    help: "Takes over when the primary fails or is rate limited.",
  },
  judge: {
    title: "Judge",
    help: "Grades written quiz answers and scores answers in evaluations.",
  },
  embedding: {
    title: "Embeddings",
    help: "Turns text into vectors for similarity search. Each model keeps its own vectors.",
  },
};

const usable = (p: Provider) => p.configured && p.reachable;
const modelsFor = (p: Provider | undefined, role: Role): string[] =>
  (role === "embedding" ? p?.embedding_models : p?.chat_models) ?? [];
const describe = (provider: string, model: string) =>
  provider === OFF || !provider ? "off" : `${provider} / ${model}`;

function ProviderStatusList({ providers }: { providers: Provider[] }) {
  return (
    <section aria-labelledby="provider-status" className="space-y-3">
      <h2 id="provider-status" className="text-lg font-semibold text-text">
        Providers
      </h2>
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {providers.map((p) => (
          <li key={p.id} className="space-y-2 rounded-xl border border-border bg-surface p-4">
            <p className="flex items-center gap-2 text-sm font-medium text-text">
              {p.local && <HardDrive aria-hidden className="size-4 text-accent" />}
              {p.label}
            </p>
            {usable(p) ? (
              <>
                <Badge variant="outline" className="text-success">
                  <CircleCheck aria-hidden /> Available
                </Badge>
                <p className="text-xs text-muted">
                  Models: {p.chat_models.length} chat, {p.embedding_models.length} embedding
                </p>
              </>
            ) : (
              <>
                <Badge variant="outline" className="border-danger">
                  <CircleAlert aria-hidden className="text-danger" /> Unavailable
                </Badge>
                <p className="text-xs text-muted">{p.reason}</p>
              </>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** How many content chunks already have a vector from the chosen embedding model. */
function VectorStatus({ view, provider, model }: { view: View; provider: string; model: string }) {
  const space = view.vector_spaces.find((s) => s.model === model);
  const total = space?.total ?? view.vector_spaces[0]?.total;
  if (space && space.current >= space.total) {
    return (
      <p className="text-xs text-muted">
        Vectors for <span className="font-mono">{model}</span>: all {space.total} chunks ready.
      </p>
    );
  }
  return (
    <div className="space-y-1 rounded-lg border border-warning/50 bg-warning/5 p-3 text-xs">
      <p className="text-text">
        {space
          ? `Only ${space.current} of ${space.total} chunks have a current vector from this model.`
          : `No vectors from this model yet${total ? ` (0 of ${total} chunks)` : ""}.`}{" "}
        Similarity search skips chunks without one. Fill them with:
      </p>
      <code className="block font-mono break-all text-muted">
        uv run --project apps/api python scripts/seed_vectors.py --embedding-provider {provider}{" "}
        --embedding-model {model}
      </code>
    </div>
  );
}

function RoleCard({ role, state, view }: { role: Role; state: RoleState; view: View }) {
  const qc = useQueryClient();
  const [provider, setProvider] = useState(state.provider || OFF);
  const [model, setModel] = useState(state.model);
  const info = ROLE_INFO[role];

  const save = useMutation({
    mutationFn: (choice: { provider: string; model: string } | null) =>
      api<View>("/admin/ai-providers", {
        method: "PUT",
        body: { [role]: choice } satisfies Body<"ProvidersIn">,
      }),
    onSuccess: (data) => {
      qc.setQueryData(AI_PROVIDERS_KEY, data);
      const next = data.roles.find((r) => r.role === role);
      if (next) {
        setProvider(next.provider || OFF);
        setModel(next.model);
      }
      void qc.invalidateQueries({ queryKey: ["tutor", "model"] });
      void qc.invalidateQueries({ queryKey: ["admin", "settings"] });
      toast.success(`${info.title} saved`, { description: "Used from the next request." });
    },
    onError: (e) =>
      toast.error("Could not save", {
        description: e instanceof ApiError ? e.message : undefined,
      }),
  });

  const selected = view.providers.find((p) => p.id === provider);
  const models = modelsFor(selected, role);
  const choose = (id: string) => {
    setProvider(id);
    const available = modelsFor(
      view.providers.find((p) => p.id === id),
      role,
    );
    const preferred = [state.model, state.default_model].find((m) => available.includes(m));
    setModel(id === OFF ? "" : (preferred ?? available[0] ?? ""));
  };

  const off = provider === OFF;
  const changed = provider !== (state.provider || OFF) || (!off && model !== state.model);
  const valid = off || (!!selected && usable(selected) && models.includes(model));
  const current = view.providers.find((p) => p.id === state.provider);
  const headingId = `role-${role}`;

  return (
    <section
      aria-labelledby={headingId}
      className="space-y-4 rounded-2xl border border-border bg-surface p-5"
    >
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id={headingId} className="text-lg font-semibold text-text">
            {info.title}
          </h2>
          <Badge variant={state.source === "admin" ? "default" : "outline"}>
            {state.source === "admin" ? "Changed here" : "Environment default"}
          </Badge>
        </div>
        <p className="text-sm text-muted">{info.help}</p>
        <p className="text-xs text-muted">
          In use:{" "}
          <span className="font-mono text-text">{describe(state.provider, state.model)}</span>
        </p>
        {current && !usable(current) && (
          <p role="alert" className="text-xs text-danger">
            {current.label} is unavailable: {current.reason}
          </p>
        )}
      </div>
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate({ provider, model: off ? "" : model });
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Provider" htmlFor={`${role}-provider`}>
            <select
              id={`${role}-provider`}
              className={fieldClass}
              value={provider}
              onChange={(e) => choose(e.target.value)}
            >
              {role === "chat_fallback" && <option value={OFF}>Off (no fallback)</option>}
              {view.providers.map((p) => {
                const note = !usable(p)
                  ? " (unavailable)"
                  : modelsFor(p, role).length === 0
                    ? " (no suitable model)"
                    : "";
                return (
                  <option key={p.id} value={p.id} disabled={!!note}>
                    {p.label}
                    {note}
                  </option>
                );
              })}
            </select>
          </Field>
          <Field label="Model" htmlFor={`${role}-model`}>
            <select
              id={`${role}-model`}
              className={fieldClass}
              value={model}
              disabled={off}
              onChange={(e) => setModel(e.target.value)}
            >
              {off && <option value="">—</option>}
              {!off && !models.includes(model) && (
                <option value={model} disabled>
                  {model || "Choose a model"}
                </option>
              )}
              {models.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </Field>
        </div>
        {role === "embedding" && model && (
          <VectorStatus view={view} provider={provider} model={model} />
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" size="sm" disabled={!changed || !valid || save.isPending}>
            {save.isPending && <Loader2 className="animate-spin" aria-hidden />}
            Save
          </Button>
          {state.source === "admin" && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={save.isPending}
              onClick={() => save.mutate(null)}
            >
              Use environment default
            </Button>
          )}
          <span className="text-xs text-muted">
            Default: {describe(state.default_provider, state.default_model)}
          </span>
        </div>
      </form>
    </section>
  );
}

export function AiProviders() {
  const q = useQuery({
    queryKey: AI_PROVIDERS_KEY,
    queryFn: () => api<View>("/admin/ai-providers"),
  });
  return (
    <div className="space-y-6">
      <PageHeader
        title="AI providers"
        description="Choose which provider and model does each job. The backend environment gives the defaults; a change here applies from the next request and is written to the audit log."
      />
      {q.isPending ? (
        <div aria-label="Checking providers" className="grid gap-6 lg:grid-cols-2">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-56" />
          ))}
        </div>
      ) : q.isError ? (
        <ErrorState
          message="We couldn't check the AI providers."
          requestId={q.error instanceof ApiError ? q.error.requestId : undefined}
          onRetry={() => void q.refetch()}
        />
      ) : (
        <>
          <ProviderStatusList providers={q.data.providers} />
          <div className="grid gap-6 lg:grid-cols-2">
            {q.data.roles.map((r) => (
              <RoleCard key={r.role} role={r.role} state={r} view={q.data} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
