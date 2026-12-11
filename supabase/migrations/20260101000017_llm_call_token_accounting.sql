-- F2: token accounting per model call. tokens_in / tokens_out stay the metered values (the
-- provider's own counts when usage_reported is true, otherwise the 4-chars-per-token estimate).
-- The estimate and the character counts are stored beside them so the estimator can be checked and
-- calibrated against real counts; call_role says which pipeline step made the call.
alter table llm_calls
  add column call_role text check (call_role is null or char_length(call_role) between 1 and 20),
  add column usage_reported boolean not null default false,
  add column est_tokens_in integer not null default 0 check (est_tokens_in >= 0),
  add column est_tokens_out integer not null default 0 check (est_tokens_out >= 0),
  add column prompt_chars integer not null default 0 check (prompt_chars >= 0),
  add column completion_chars integer not null default 0 check (completion_chars >= 0),
  add column cached_tokens integer not null default 0 check (cached_tokens >= 0),
  add column reasoning_tokens integer not null default 0 check (reasoning_tokens >= 0);

create index llm_calls_role_idx on llm_calls (provider, model, call_role, created_at desc);
