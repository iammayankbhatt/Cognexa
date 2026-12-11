-- Finish Mode F1: one vector space per embedding model, so vectors from different models are never
-- compared and switching models does not throw the other model's vectors away.
--
-- content_chunks.embedding / embedding_hash / embedding_model (migrations 02 and 07) are no longer
-- read or written. They are left in place: dropping columns is destructive and gains nothing.

create table chunk_embeddings (
  chunk_id text not null references content_chunks (id) on delete cascade,
  embedding_model text not null check (char_length(embedding_model) between 1 and 200),
  embedding vector(768) not null,
  -- content_chunks.content_hash at the time of embedding; a different hash means the vector is stale
  content_hash text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (chunk_id, embedding_model)
);

-- Search is exact (no HNSW index): a few hundred chunks per model are scanned in milliseconds, and
-- an approximate index shared by several models returns fewer than k rows once it is filtered by
-- model. Exact search also keeps the plain-RAG baseline deterministic for evaluation.
create index chunk_embeddings_model_idx on chunk_embeddings (embedding_model);

create trigger chunk_embeddings_updated_at before update on chunk_embeddings
  for each row execute function set_updated_at();

-- Backend only.
alter table chunk_embeddings enable row level security;
revoke all on chunk_embeddings from anon, authenticated;

-- Keep the vectors that already exist.
insert into chunk_embeddings (chunk_id, embedding_model, embedding, content_hash)
select id, embedding_model, embedding, embedding_hash
from content_chunks
where embedding is not null and embedding_model is not null;
