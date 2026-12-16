# Optional model adapters

The [project session](session.md) starts offline. A model can help find project records when the user's wording differs from the stored terms, or label notes the local rules miss. The final answer still quotes original records. The host owns the folder, review and approval.

## Choose what the model may see

Use a disposable project with fictional data for initial checks. A provider can receive sensitive project details even after filtering. A request may incur charges and the endpoint may log or retain it. Check who operates the endpoint and which data may leave the machine. A local endpoint could itself forward requests.

| `--use-for` | When requests happen | Data sent with model instructions |
| --- | --- | --- |
| `planner` | A natural-language question passes the project retrieval gate | The question, remaining lookups and this turn's lookup results. These can include search terms, active project excerpts, IDs, confidence and update dates. |
| `classifier` | `/review` or “save memory” with eligible notes | Filtered staged user lines keyed by evidence reference. Every review may resend the lines. |
| `both` | Either event above | Separate requests to the same model. The service may associate them. |

A planner may ask for a general project handoff, so assume it can see any active record in the selected project. Context selects a SOUL variant. It does **not** partition project records. The client omits the profile, global index, history files, folder path, Git revision, prior turns and approval information from the model packets. Text you include in a question, note or project record can still disclose those details.

Use `/resume`, `/tasks`, `/plan`, `/next`, `/search TERMS`, `/preferences`, `/questions` and `/history TERMS` for local reads. The [daily views](daily.md), personal goal commands and deadline settings stay local. An included project's records never enter the model packet. Staging a note makes no request. Run `/local` **before** discussing private material or reviewing private notes. It disconnects both callbacks for this session, preserves staged edits and invalidates the current preview. It cannot retract earlier requests.

## Start a session

The [fictional handoff](session.md#try-a-fictional-handoff) uses only the default local rules. With an existing disposable folder and a model served by a trusted local Ollama instance, this example delegates lookup planning and keeps classification local. Supply the installed model ID in `MODEL_ID`.

```sh
python3 agent.py --root "$VAULT" --project atlas --context work \
  --provider ollama --model "$MODEL_ID" --use-for planner
```

For a host with an authorized API key in its environment, this example delegates only classification. Use an available model ID that supports JSON output. No provider, model or role is selected from environment variables.

```sh
python3 agent.py --root "$VAULT" --project atlas --context work \
  --provider openai --model "$MODEL_ID" --use-for classifier
```

The opening JSON reports the provider and enabled roles. With classifier access, try a single fictional note such as `/note The reader accepts UTF-8.` and run `/review`. Inspect proposed titles, types, original claims and skipped lines. Use `/discard` to clear the draft. Only an interactive `/save` followed by explicit terminal approval can commit a session checkpoint.

## Provider settings

Each built-in adapter has a fixed endpoint. Supply credentials through a trusted process environment. Keep keys out of the repository, memory, prompts and command arguments. These are API clients. They do not connect a browser session or sync a hosted project.

| Provider flag | Protocol reference | Credential variable | Adapter behavior |
| --- | --- | --- | --- |
| `openai` | [Responses](https://developers.openai.com/api/reference/resources/responses/methods/create) | `OPENAI_API_KEY` | Requests JSON object output and sets `store` to false. |
| `anthropic` | [Messages](https://platform.claude.com/docs/en/api/messages/create) | `ANTHROPIC_API_KEY` | Uses the 2026-10-21 version header and bearer authentication. |
| `gemini` | [Generate content](https://ai.google.dev/api/generate-content) | `GEMINI_API_KEY` | Uses the bare model ID and requests JSON output. |
| `zai` | [Z.ai](https://docs.z.ai/guides/overview/quick-start) | `ZAI_API_KEY` | Uses the standard Chat Completions endpoint. |
| `deepseek` | [DeepSeek](https://api-docs.deepseek.com/) | `DEEPSEEK_API_KEY` | Uses Chat Completions. |
| `ollama` | [Ollama](https://docs.ollama.com/api/openai-compatibility) | None | Calls `127.0.0.1:11434` over HTTP. |
| `compatible` | [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) | Optional `MEMORY_COMPATIBLE_API_KEY` | Requires `--endpoint` with the complete POST URL, including the path. |

Only `compatible` accepts custom endpoints. Use HTTPS or literal loopback HTTP (`127.0.0.1` or `[::1]`). URLs containing credentials, queries or fragments are refused. A configured compatible key goes to **whichever compatible endpoint you choose**. Unset it when switching to a service that does not require it. The transport makes one direct POST per call with no redirects, proxy inheritance or automatic retries.

## Failure and recovery

- One question allows up to three distinct lookups plus one final selection. Reviews make at most one classification request each. A save uses the local preview and makes no model request.
- Requests are limited to 64 KiB and responses to 256 KiB. The socket timeout defaults to 30 seconds. Set `--timeout` above zero and at most 120 seconds. This is a wait limit for socket operations, not a total turn deadline.
- The client expects a single complete JSON object. It rejects incomplete responses, extra prose, Markdown fences and duplicate keys. The session validates the [lookup actions](session.md#optional-planner) and [classification labels](conversation.md#optional-model-classification). A classifier returns an object containing a single `labels` array. The host supplies the actual claim text.
- A provider error leaves notes staged. Use `/local` followed by the question or `/review` to continue offline. If the revision changed, run `/reload` and recheck edit targets first. Missing records, poor choices and misclassification remain possible even with valid JSON.

## Embed in a trusted host

```python
from agent import Session
from providers import Provider

model = Provider("ollama", model_id)
session = Session(private_folder, "atlas", "work", planner=model.plan)
```

Pass `classifier=model.classify` separately if authorized. Keep model responses out of `session.turn` and the approval callback. The model can request reads and propose labels only.

The [adapter tests](../tests/test_providers.py) use protocol fixtures and a loopback HTTP server with synthetic data. They check request boundaries, failure handling and approval behavior. Live model quality, availability and account-specific compatibility remain unverified.
