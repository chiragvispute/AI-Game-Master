# AI log notes

- The supplied workspace had `CLAUDE.md` and the candidate brief PDF, but no
  starter world, rules, eval fixtures, or application code. The original
  Hearthlight world and its rules are authored from the PDF contract.
- Kept a small 8-room world and a single compact Python/FastAPI application
  structure; deterministic game rules stay outside the model layer.
- Initialized Git because the workspace did not contain a repository and the
  project requires phase-by-phase commits.
- No runtime model has been called yet. Real-model latency and parser quality
  remain unmeasured until Ollama is available.
