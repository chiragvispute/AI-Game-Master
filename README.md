# Hearthlight — AI Game Master

A family-friendly, local-first text adventure built with Python, FastAPI,
SQLite, and plain HTML/CSS/JavaScript. A local OpenAI-compatible model can
parse and narrate; deterministic Python code alone decides whether actions
change game state. `MOCK_LLM=1` runs the full game without a model.


DEMO LINK: https://drive.google.com/file/d/1XhbvG82RWzgmquS3kVPuRo7AKN4YzRyw/view?usp=sharing


SCREENSHOTS:

<img width="1919" height="939" alt="Screenshot 2026-12-01 102413" src="https://github.com/user-attachments/assets/fa41ceeb-3d3a-4607-a0bf-da6c40a40679" />
<img width="1919" height="944" alt="Screenshot 2026-12-01 102348" src="https://github.com/user-attachments/assets/72cb9022-4e2e-4a55-bdad-9646dfb684d8" />


ARCHITECTURE DIGRAM:

<img width="1536" height="1024" alt="Pastel AI Game System Flowchart" src="https://github.com/user-attachments/assets/d342b552-117c-4b80-8368-447acf438ee5" />


## Quick start (Windows PowerShell)

From the project directory:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:MOCK_LLM = "1"
python -m app.run
```

Open `http://127.0.0.1:8000`. Mock mode runs the complete game offline and is
the recommended way to record a predictable demo. If PowerShell blocks
activation, run commands with `.venv\Scripts\python.exe` instead.

The parser proposes actions, while the engine validates and applies them in
order. It stops at the first invalid action. Model failures leave the stored
state unchanged. The UI reads world names from the API rather than maintaining
a second copy of the world's IDs and labels.

## Playing the adventure

The goal is to light the beacon in the lantern room. You begin in the cellar
with five coins. Find the coin purse, sell it to Marlo, and buy the iron key
and matches. The brass key opens an optional route. Try commands such as
`look around`, `take the old coin purse`, `go up`, `talk to Marlo`, and
`buy the matches`. The UI shows the current room, exits, items, inventory,
health, coins, and status.

## World and rules

The world has eight rooms, twelve items, two locked routes, and a shopkeeper.
The route to the beacon requires a trade: sell a found item, then buy the iron
key and matches. See [world.yaml](./world.yaml) and [RULES.md](./RULES.md).

**No starter kit was provided.** The supplied workspace contained the PDF
candidate brief and `CLAUDE.md`, but not a world file, rules file, or eval
fixtures. Therefore `world.yaml`, `RULES.md`, and the eval files were authored
from the PDF as directed in `CLAUDE.md`.

## Tests and evaluation

Run the unit/API tests with `python -m pytest -q`. Run the full mock evaluation
with `$env:MOCK_LLM = "1"; python -m eval.run_local`. It replays the authored
sample sessions, winning walkthrough, adversarial cases, and a separate
60-turn latency check. The runner writes [eval_results.json](./eval_results.json)
and [eval/failure_analysis.md](./eval/failure_analysis.md).

The latest complete evaluation is mock-mode only: action accuracy **1.00**,
state match **1.00**, **0** invariant violations, and the walkthrough won.
These results measure the deterministic mock/parser and engine path, not Qwen.

A separate local Qwen3:1.7B sample covered **10 turns**: exact action match
**6/10 (60%)**, expected-state match **2/10 (20%)**, **0** invariant
violations, latency p50 **14.55s**, p90 **20.28s**, mean **16.00s**. It is a
small diagnostic sample, not the full model evaluation; several simple
movement commands produced no action. The full Qwen evaluation was not
completed. Do not present the mock metrics as real-model results.

The user supplied additional historical Qwen findings from earlier runs.
They are summarized in [FINDINGS.md](./FINDINGS.md), with the original
run's caveats and a note that its world fixtures differ from this workspace.
Those historical numbers are not a replacement for the current evaluation
results above.

## Configuration

Copy `.env.example` as a reference and set the variables in your shell:

- `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`: local model endpoint. For Ollama
  on port 11434, the client uses Ollama's native chat endpoint with thinking
  disabled; other endpoints use OpenAI-compatible chat completions.
- `MOCK_LLM`: `1` for the offline mock; `0` to call the configured model.
- `LLM_TIMEOUT_S`: model request timeout.
- `DB_PATH`, `LOG_PATH`: SQLite and JSONL locations.
- `PORT`: local server port.
- `EVAL_HARDWARE`: hardware description written to the evaluation results.

The application does not load `.env` automatically; exporting variables keeps
runtime configuration explicit.

For local Ollama model mode, start Ollama and configure the shell before
launching:

```powershell
$env:MOCK_LLM = "0"
$env:LLM_BASE_URL = "http://localhost:11434/v1"
$env:LLM_MODEL = "qwen3:1.7b"
$env:LLM_API_KEY = "none"
$env:LLM_TIMEOUT_S = "30"
python -m app.run
```

For a full model evaluation, use the same model variables and run
`python -m eval.run_local`. It may take a long time on CPU because it makes
many sequential model requests. The local Qwen full evaluation has not been
completed for this project.

## Known limitations

- Local model timings depend on CPU/GPU and model loading. On the tested
  machine, Qwen3:1.7B returned some correct actions but missed simple movement
  commands in the 10-turn sample. Qwen3:4B timed out on a single app turn; the
  full Qwen3:4B evaluation and performance on grading hardware are unverified.
- GPU acceleration was not verified. The mock parser supports a compact set
  of command forms and is a development aid, not a general language model.
- SQLite persistence and the debug endpoint are intended for a local take-home
  project, not a hardened multi-user deployment.
- The save/load interface is per-session and has no account or access-control
  layer.
