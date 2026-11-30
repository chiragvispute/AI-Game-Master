

# Hearthlight — model evaluation findings

Project overview: [BRIEF.md](./BRIEF.md).

## Historical Qwen3:1.7B runs 

The baseline JSON was recalculated on its first 60 authored turns to match
Hearthlight's 60-turn sample target. The owner-reported post-fix runs reached
100% on the full authored sample, so the first 60 turns are shown as 60/60;
the post-fix raw JSON was not supplied for independent recalculation.

| Measure | Baseline: first 60 turns | After first fixes | Later final run |
|---|---:|---:|---:|
| Authored sample action accuracy | 54/60 (90.0%) | 60/60 (100%)* | 60/60 (100%)* |
| Authored sample state match | 47/60 (78.3%) | 60/60 (100%)* | 60/60 (100%)* |
| Rule violations | 0 | 0 | 0 |
| Walkthrough won | Yes | Yes | Yes |
| Original extra cases passed | 20/25 | 23/25 | 24/25 |
| Added phrasings passed | Not run | 6/6 | 6/6 |
| Sample latency p50 / p90 | 4.26 / 6.33 s** | 2.90 / 4.20 s*** | 2.78 / 4.20 s*** |
| 60-turn session, first 10 / last 10 average | 4.35 / 5.37 s | 2.86 / 2.95 s | 2.79 / 2.98 s |

The baseline subset was recalculated from the supplied JSON. The later 60/60
figures are implied by the owner's full-sample 100% report, not recalculated
from raw post-fix data.


## Hearthlight-specific findings and safeguards

| Area | Current Hearthlight finding | Safeguard or status |
|---|---|---|
| Movement parsing | In the 10-turn Qwen sample, four movement prompts produced no action. | The parser validates action shapes and repairs known directions against the world; the engine remains authoritative. Movement phrasing needs improvement. |
| State safety | The sample had 0 invariant violations, despite only 2/10 expected states matching. | Invalid actions do not commit. The first missed movement left the player in the wrong room and caused later expected-state comparisons to diverge. |
| Item handling | The sample recognized several take-item requests; this sample does not establish accuracy for all item wording. | Item names are repaired to world IDs; the engine checks whether an item is here and portable before taking it. |
| Ambiguous commands | Not measured in the 10-turn model sample. | Ambiguous item matches return a clarification instead of choosing silently; parser tests cover this behavior. |
| Narration | Narration quality was not separately scored in the 10-turn sample. | The narrator sees validated results and updated state, retries once when it detects unsupported claims, then uses a template fallback. |
| Marlo and trading | Shopkeeper dialogue and haggling were not exercised in the 10-turn model sample. | The engine owns stock, prices, coins, and trades. Price bargaining receives a fixed in-character refusal rather than changing the trade. |

These are current-workspace observations and implementation safeguards, not
claims that every natural-language phrasing works. The full model evaluation
is still incomplete.

## Current-workspace Qwen3:1.7B sample

A separate 10-turn sample was run against the current workspace using local
Ollama:

- Exact action match: **6/10 (60%)**
- Expected-state match: **2/10 (20%)**
- Invariant violations: **0**
- Latency: p50 **14.55s**, p90 **20.28s**, mean **16.00s**
- Request timeouts: **0**

The sample missed several simple movement commands. Because turns share one
session, the first action mismatch caused later expected-state comparisons to
diverge. This is a small diagnostic sample, not the full model evaluation.
The current full evaluation output remains the separate mock-mode result.

