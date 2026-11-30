# AI log notes - This is the logs of Copliot Fusion used for testing

- The supplied workspace had `CLAUDE.md` and the candidate brief PDF, but no
  starter world, rules, eval fixtures, or application code. The original
  Hearthlight world and its rules are authored from the PDF contract.
- Kept a small 8-room world and a single compact Python/FastAPI application
  structure; deterministic game rules stay outside the model layer.
- Initialized Git because the workspace did not contain a repository and the
  project requires phase-by-phase commits.
- The first engine test run caught a walkthrough assumption about the reverse
  side of a locked door. I made the test explicitly unlock that side and kept
  both directions locked until the key is used.
- Phase 1 validation: `python -m pytest -q` passed 47 tests, including
  randomized action sequences with invariant checks.
- Phase 2 validation: 71 tests passed. Replaying all 60 authored fixture turns
  through the mock parser and engine matched their expected actions and public
  state; the first replay found three expectation/parser mismatches, which were
  corrected and rechecked.
- Ollama was later installed and `qwen3:4b` pulled. A direct, short
  OpenAI-compatible chat request succeeded in 35.22 seconds. A full app parser
  request timed out at about 122.5 seconds with `LLM_TIMEOUT_S=120`; Ollama
  reports the model running on 100% CPU, and `/api/show` reports its only
  thinking mode as `true`. `nvidia-smi` is unavailable, so GPU acceleration
  was not verified. Real-model gameplay therefore remains unverified.
- Added the browser client and mounted `/static`; the API test now checks that
  the page and both assets are served. The first test attempt found that the
  workspace virtual environment had FastAPI 0.165 / Starlette 1.10 but no
  `httpx`, and that this Starlette test client requires `httpx2`. Added
  compatible dependency bounds in `requirements.txt`; after installing them,
  all 90 tests passed.
- The first end-to-end evaluation launch found that executing `eval/run_eval.py`
  by filename did not put the project root on Python's import path. The local
  runner now launches it as a module from the project root.
- The browser smoke test found that author-level `display:flex` rules overrode
  the browser's default `[hidden]` styling for the thinking and error panels.
  Added an explicit hidden-state rule before continuing the UI check.
- Ollama diagnostics found that its service and model were available; the
  timeout is due to the slow, CPU-only Qwen3 inference rather than a missing
  model or unreachable Ollama endpoint. An attempted controlled app-server
  launch could not bind to port 8001 because another local process already
  owns it; that process was left untouched.
- A Qwen3:1.7b OpenAI-compatible smoke test took 68 seconds and claimed a
  "look around" action also took an item. The parser now normalizes generic
  room-look targets, and the narrator retries/falls back when it claims an
  action the engine did not validate. Ollama's native `/api/chat` with
  `think: false` returned a short JSON response in 2.83 seconds; the app now
  uses that path only for Ollama on port 11434 and retains the OpenAI-compatible
  path for other endpoints. After the change, Qwen3:1.7b completed a look turn
  in 8.73 seconds and a take-item turn in 10.42 seconds, with matching state.
  Qwen3:4b still timed out at 63 seconds with a 60-second request timeout, and
  Qwen3:0.6b returned malformed JSON in its smoke test. Both models ran on CPU.
- A later 10-turn Qwen3:1.7b run against the first authored sample session
  completed without request timeouts: exact action match 6/10, expected-state
  match 2/10, zero invariant violations, p50 14.55 seconds, p90 20.28 seconds,
  and mean 16.00 seconds. The first movement mismatch caused subsequent
  expected-state comparisons to diverge. Full model evaluation was not
  completed; the saved full evaluation remains the mock-mode run.
