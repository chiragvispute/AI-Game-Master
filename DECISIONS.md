# Design decisions

1. **The code owns state.** The model proposes actions and prose only; the
   engine validates actions against the configured world before committing.
2. **Thinking is disabled for local Ollama.** On port 11434, the client uses
   Ollama's native chat endpoint with `think: false`; other configured endpoints
   use OpenAI-compatible chat completions. Using only the compatibility endpoint
   was simpler, but Ollama ignored its thinking setting and made local Qwen
   turns very slow. `<think>...</think>` blocks are stripped on either path.
3. **Parser repair is bounded.** JSON is retried once with the parse error;
   names are resolved to configured IDs, and unresolved ambiguity asks the
   player rather than guessing.
4
5. **Session state uses SQLite.** Each session survives application restarts,
   while a save is an explicit restorable snapshot.
6. **The world is data-driven.** Room exits, items, and declared item effects
   live in `world.yaml`; the engine does not hardcode the authored world.
7. **The starter-kit absence is explicit.** The workspace included the brief
   and `CLAUDE.md` but no starter world, rules, or evaluation fixtures, so
   `world.yaml`, `RULES.md`, and eval inputs were authored from the PDF.
8. **The UI avoids a build step.** Plain HTML, CSS, and JavaScript keep setup
   local and small while preserving keyboard-accessible controls.
9. **Offline mode is the default for run/eval.** The mock parser makes the
   experience reproducible without Ollama; `MOCK_LLM=0` opts into the configured
   local model.
