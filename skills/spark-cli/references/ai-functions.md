# Spark AI Functions

Use this guide for pandas/PySpark AI Functions and direct Fabric LLM clients. Live work follows the selected mode; notebook cells also need the authoring Notebook Codegen Invariants.

Explanation/code-only requests return inline code/advice without discovery, inference, execution, persistence or unrequested files, overriding live-execution rules.

Check the current [overview](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/overview) for setup and billing/configuration below for model settings.

For file input, see the [multimodal guide](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/multimodal-overview); for direct clients, see the [SDK guide](https://learn.microsoft.com/en-us/fabric/data-science/ai-services/how-to-use-openai-python-sdk).

## Livy consumption workflow

Livy code-only requests return statements without creating or executing a session.
Use `.show()` for PySpark results; `display()` is notebook-only. If collecting optional `ai.stats`, use `.show()` and disclose that it may repeat billed inference.

For saved notebook execution, use the [Notebook Jobs API](https://learn.microsoft.com/en-us/fabric/data-engineering/notebook-public-api).
Livy supports Spark execution but does not guarantee valid AI workload context.
Runtime 1.3+, a successful import, or an `idle` session alone does not prove inference.

1. For an authorized Livy request, follow `consumption.md` to create/select the session and submit bounded PySpark. Retain `error_col="AIError"` and poll to terminal completion.
2. Inspect actual rows and `AIError`, not just statement status. Cache and fully materialize returned columns for output reuse; do not assume this caches statistics.
3. If `BAD_REQUEST` says workload operation context is missing or invalid, report the service failure and stop. Do not fabricate context headers, hide error columns, substitute output, or retry until green. A notebook run is a separately authorized diagnostic alternative, not a proven fix.
4. Report AI Functions versus Spark compute charges and output-review requirements. Clean up the owned session; create a saved notebook only for an authorized authoring request.

## Contents

- [Livy consumption workflow](#livy-consumption-workflow)
- [Choose AI Functions, Foundry Tools, or direct APIs](#choose-ai-functions-foundry-tools-or-direct-apis)
- [Runtime and API decision](#runtime-and-api-decision)
- [AI transformation selection and result handling](#ai-transformation-selection-and-result-handling)
- [Configuration boundaries](#configuration-boundaries)
- [Multimodal file rules](#multimodal-file-rules)
- [Notebook authoring workflow](#notebook-authoring-workflow)
- [Official sample notebooks](#official-sample-notebooks)
- [Direct SDK boundary](#direct-sdk-boundary)
- [MUST](#must)
- [PREFER](#prefer)
- [AVOID](#avoid)

## Choose AI Functions, Foundry Tools, or direct APIs

Use pandas/PySpark AI Functions to enrich text, images, and PDFs into fields,
categories, summaries, or schema-constrained results. Author one transformation
for Fabric to process the rows, not an agent conversation per record.
Concurrency and less repeated context can reduce latency and cost; benchmark
input, quality, model usage, and compute before claiming a specific gain.

Reuse the reviewed notebook in a data pipeline, parameterize its input and output,
and process new or changed records rather than recomputing unchanged enrichment.
Keep the prompt, schema, and model configuration with the code. The workflow is
repeatable; generated values are not guaranteed to be identical between runs.

[Foundry Tools in Fabric](https://learn.microsoft.com/en-us/fabric/data-science/ai-services/ai-services-overview)
also include hosted LLMs. Choose by the required result:

| Need | Prefer | Why |
|---|---|---|
| Summarize, classify, extract, translate, or enrich DataFrame rows | Purpose-built AI Function | Concise DataFrame API with built-in orchestration and usage statistics |
| Apply nuanced custom instructions or require a strict output contract | `ai.generate_response` | Custom `prompt` plus text, JSON object, JSON Schema, or Pydantic `response_format` |
| Detect or redact PII, detect language, link entities, or use task-specific translation or transliteration | Specialized Foundry Tool | Task-specific API and response contract |
| Control the complete model request, client lifecycle, retries, or unsupported parameters | Direct SDK or SynapseML | Lower-level orchestration and API control |

## Runtime and API decision

AI Functions require Fabric Runtime 1.3 or later; setup depends on the runtime and DataFrame API.

| Surface | Import | Use when |
|---|---|---|
| pandas | `import synapse.ml.aifunc as aifunc` | Data is already small or single-node |
| PySpark | `import synapse.ml.spark.aifunc as aifunc` | Data is distributed or conversion to pandas would be wasteful |

Use the setup path documented for the selected runtime:

| Runtime and surface | Setup decision |
|---|---|
| pandas in the Fabric Python runtime | Install the AI Functions wheel files documented by the overview |
| pandas on Fabric Runtime 2.0 | Install `nest_asyncio`, then apply the documented model, reasoning-effort, and temperature settings |
| pandas on other supported Spark runtimes | Most AI Functions usage needs no additional installation |
| PySpark on a supported Spark runtime | No additional AI Functions installation; Runtime 2.0 still needs the documented model settings and temperature reset |

For Spark 4.1, read `runtime-2-0-ai-functions.md` from the dispatcher's task-specific index.
It overrides the configuration examples below: pandas uses `temperature = None`;
PySpark uses `reset_temperature()`. No added package does not mean no configuration.

For pandas, install `openai` 1.99.5 or later only when the notebook needs
SDK-native client behavior or Pydantic response formats. It is optional for
ordinary `df.ai.*` calls.

Keep pandas and PySpark configuration syntax separate. For models, concurrency, reasoning effort, progress reporting, and custom endpoints, follow the current [pandas configuration](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pandas/configuration) or [PySpark configuration](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pyspark/configuration) page rather than copying settings between surfaces. Never embed custom-endpoint keys in notebook code.

## AI transformation selection and result handling

| Function | Use for | File input |
|---|---|---|
| `ai.analyze_sentiment` | Positive, negative, mixed, or neutral sentiment | Yes |
| `ai.classify` | One of the caller-provided labels | Yes |
| `ai.embed` | Vector embeddings for text | No |
| `ai.extract` | Named or schema-driven fields | Yes |
| `ai.fix_grammar` | Spelling, grammar, and punctuation correction | Yes |
| `ai.generate_response` | Custom instructions or enrichment | Yes |
| `ai.similarity` | Semantic similarity for text | No |
| `ai.summarize` | Concise summaries | Yes |
| `ai.translate` | Translation into a requested language | Yes |

Use `ai.generate_response` when instructions or output contracts need
customization, not to recreate a purpose-built function.

- pandas single-column functions normally extend a Series. DataFrame-level
  `summarize` and `generate_response` can use the row as context.
- PySpark functions return a new DataFrame. Set `output_col` only on functions
  that document it, and retain a named `error_col` when downstream logic must
  distinguish failed calls from valid nulls.
- `ai.extract`: one column per label; no `output_col`. Types require
  `aifunc.ExtractLabel(label="rating", type="integer")`, not `name`/descriptions.
- pandas: `series.ai.extract(label1, label2)`; `labels=` raises `TypeError`.
  PySpark: `df.ai.extract(labels=[...], input_col="review_text")`.
- A literal DataFrame `generate_response` prompt uses row context. Use
  `is_prompt_template=True` with `{column_name}` placeholders when only named
  columns should be sent.
- Supported `response_format` choices include `"text"`, `"json_object"`, a
  strict JSON Schema, and a Pydantic `BaseModel`. For
  `response_format={"type": "json_object"}`, include the word `JSON` in the
  prompt. Prefer a strict schema for machine-consumed output and validate it
  before downstream use.

See the current [pandas `generate_response`](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pandas/generate-response)
or [PySpark `generate_response`](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pyspark/generate-response)
page before emitting parameters. For example,
[PySpark `ai.extract`](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/pyspark/extract)
documents `error_col`, but not `output_col`.

## Configuration boundaries

Choose a built-in deployment from the current
[Language models billing table](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/billing#language-models)
and confirm API/response-format support on the selected configuration page.
Compare input, cached-input and output rates. For straightforward high-volume
work, prefer the default or least costly model that meets the requirement.
For nuanced, multi-step or schema-sensitive work, follow the
[model migration guidance](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/billing#model-migration-guidance)
and compare a higher-capability model and supported reasoning efforts on a
bounded sample. Explain the selection and cost tradeoff; inspect `ai.stats`
before scaling. Models and rates can change.

Use the selected runtime's syntax and replace the example placeholders with
values resolved from those current pages before returning code.

```python
# pandas
import synapse.ml.aifunc as aifunc

# Resolve these values from the current billing and configuration pages.
selected_model = "<current deployment name>"
selected_reasoning_effort = "<supported effort for this workload>"

aifunc.default_conf.model_deployment_name = selected_model
aifunc.default_conf.verbosity = "low"
aifunc.default_conf.reasoning_effort = selected_reasoning_effort
aifunc.default_conf.temperature = aifunc.NOT_GIVEN
aifunc.default_conf.top_p = aifunc.NOT_GIVEN
```

```python
# PySpark
import synapse.ml.spark.aifunc as aifunc

# Resolve these values from the current billing and configuration pages.
selected_model = "<current deployment name>"
selected_reasoning_effort = "<supported effort for this workload>"

aifunc.default_conf.set_deployment_name(selected_model)
aifunc.default_conf.set_reasoning_effort(selected_reasoning_effort)
aifunc.default_conf.set_verbosity("low")
```

| Concern | pandas | PySpark |
|---|---|---|
| Global settings | Properties on `aifunc.default_conf` (`aifunc.Conf`) | Setter methods on `aifunc.default_conf` (`OpenAIDefaults`) |
| Per-call settings | `conf=Conf(...)` where documented | Camel-case call parameters where documented |
| Default concurrency | 200 | 200 per worker |
| Documented maximum | 1,000 | 1,000 per worker |
| Custom endpoint | OpenAI-compatible client plus `aifunc.setup(...)` | URL, key, deployment, and API-type setters |

OpenAI models use the Responses API by default. Non-OpenAI Foundry models
commonly require `api_type="chat_completions"`. A custom model must support the
requested response format, and custom Foundry resources do not support
`ai.embed` or `ai.similarity`. Check provider availability, retention, and
billing separately, and never embed endpoint keys in generated code.

## Multimodal file rules

- File support is preview. Supported inputs include documented images, PDFs, and text files up to 50 MB each.
- Office files are not direct inputs; convert them to PDF, CSV, or another supported form.
- File paths can be local or use supported `http://`, `https://`, `wasbs://`,
  `abfs://`, or `abfss://` URLs.
- File-path input uses the Responses API. Do not select Chat Completions for file paths.
- pandas string columns use `column_type="path"`; DataFrame-level calls use `column_type_dict`.
- PySpark string columns use `input_col_type="path"`; multi-column calls use `col_types`.
- `aifunc.load(...)` loads supported files into structured rows and returns both the DataFrame and inferred schema.

## Notebook authoring workflow

1. Use the requested API/runtime and supplied context. Otherwise, prefer pandas for small data or PySpark for distributed data; clarify missing inputs affecting correctness, disclosure, cost, or the write target.
2. Emit the matching setup and import; do not mix configuration APIs.
3. Start with a bounded sample and only documented functions.
4. For files, show the correct path parameter and preview limitations.
5. Handle statistics by API:
   - **pandas:** read `ai.stats` from the AI-generated result Series/DataFrame, such as `summaries.ai.stats` or `extracted.ai.stats`, not an untouched input column. Pandas AI Functions execute eagerly; reading their accumulated statistics does not repeat inference. See [monitoring runtime usage](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/billing#monitor-runtime-usage).
   - **PySpark:** cache and fully materialize AI output before display/reuse. The SDK may keep a separate usage-bearing DataFrame for `ai.stats`, so its optional collection can repeat billed inference and describe different values. Disclose that cost; validate the runtime before claiming stats match the displayed output. Release the cache after all consumers finish.
   When collecting statistics, report successes, exceptions, harmful or unevaluated rows, token usage, input types, client type, and model when present.
6. Require human review before saving results or automating downstream use.
7. Explain that built-in model usage appears under the AI Functions operation in the Copilot and AI meter, while Spark compute is billed separately.

```python
# This code uses AI. Always review output for mistakes.
import synapse.ml.spark.aifunc as aifunc

reviews = spark.createDataFrame(
    [("The room was clean, but check-in was slow.", "standard")],
    ["review_text", "customer_tier"],
)
result = reviews.limit(100).ai.classify(
    labels=["service", "cleanliness", "location", "other"],
    input_col="review_text",
    output_col="category",
).cache()
_ = result.count()
result.show()
# Optional: may repeat billed inference and need not match the displayed result.
# result.ai.stats.show()
```

```python
# pandas: bound inputs before inference, not just the displayed output.
import synapse.ml.aifunc as aifunc

sample_documents = documents.head(10).copy()
sample_documents["summary"] = sample_documents["file_path"].ai.summarize(column_type="path")
```

```python
# PySpark file-path column
import synapse.ml.spark.aifunc as aifunc

extracted = documents_spark.limit(10).ai.extract(
    labels=[aifunc.ExtractLabel(label="invoice_total", type="number", max_items=1)],
    input_col="file_path",
    input_col_type="path",
    error_col="extract_error",
).cache()
_ = extracted.count()
extracted.show()
# Optional: may repeat billed inference and need not match the displayed result.
# extracted.ai.stats.show()
```

```python
# Use a sample folder containing at most 10 selected files, not the full collection.
# aifunc.load processes every file in that folder.
files, inferred_schema = aifunc.load(
    "Files/invoices_sample",
    prompt="Extract invoice number, supplier, total amount, and currency.",
)
display(files)
```

Use a strict response format when a purpose-built function cannot express a
complex output contract:

```python
response_format = {
    "type": "json_schema",
    "json_schema": {
        "name": "review_triage",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "category": {"type": "string"},
                "urgency": {"type": "integer"},
            },
            "required": ["category", "urgency"],
            "additionalProperties": False,
        },
    },
}
triage = reviews.limit(100).ai.generate_response(
    prompt="Use {review_text} and {customer_tier}. Return JSON triage.",
    is_prompt_template=True,
    response_format=response_format,
    output_col="triage_json",
    error_col="triage_error",
).cache()
_ = triage.count()
triage.show()
# Optional: may repeat billed inference and need not match the displayed result.
# triage.ai.stats.show()
```

## Official sample notebooks

- [pandas starter notebook](https://github.com/microsoft/fabric-samples/blob/main/docs-samples/data-science/ai-functions/starter-notebooks/AIFunctions-pandas-starter-notebook.ipynb)
- [PySpark starter notebook](https://github.com/microsoft/fabric-samples/blob/main/docs-samples/data-science/ai-functions/starter-notebooks/AIFunctions-PySpark-starter-notebook.ipynb)
- [Typed `ExtractLabel` extraction notebook](https://github.com/microsoft/fabric-toolbox/blob/main/samples/notebook_aifunctions/aifunc_extractlabel_extraction.ipynb)
- [AI Functions evaluation notebooks](https://github.com/microsoft/fabric-samples/tree/main/docs-samples/data-science/ai-functions/eval-notebooks)

## Direct SDK boundary

Use direct clients when the task needs request or client control that AI Functions
cannot provide, not as the default per-row enrichment loop. A direct Fabric LLM
call is not a `df.ai.*` call. For the external SDK, install the documented version
in a separate cell:

```python
%pip install "openai>=1.99.5" httpx
```

```python
from synapse.ml.fabric.credentials import get_openai_httpx_sync_client
import openai

client = openai.AzureOpenAI(
    http_client=get_openai_httpx_sync_client(),
    api_version="2025-04-01-preview",
)
```

`httpx` is required by Fabric's helper; install it alongside `openai`.

Alternatively, after runtime-specific pandas setup, use the built-in clients:

```python
import synapse.ml.aifunc as aifunc

client = aifunc.session.client_sync
async_client = aifunc.session.client_async
```

No separate SDK install, API key, endpoint, or authentication is needed; the
Runtime 2.0 pandas `nest_asyncio` workaround still applies. Both clients support
Responses, Chat Completions, and Embeddings. For async Responses, use
`await async_client.responses.create(...)`. The rules below apply to both setups.

The Responses API is recommended for new implementations. Select a deployment
from the current Fabric model documentation rather than copying a cached model
name:

```python
response = client.responses.create(
    model="<supported-model-deployment>",
    input="Summarize this review: The room was clean, but check-in was slow.",
    store=False,
)
print(response.output_text)
```

Every direct Responses call must set `store=False`. The Fabric LLM endpoint
does not support response storage, `store=True`, or `previous_response_id`.
Do not add `store` to Chat Completions, embeddings, or any `df.ai.*` method.

## MUST

- Match setup, import, configuration, and path parameters to the selected surface.
- Resolve built-in deployment names from the current AI Functions billing
  table; never hardcode a cached model name.
- Set `output_col` only where the selected function documents it.
- Bound the first run and require output review. Treat PySpark `ai.stats` collection as optional with possible extra inference charges, not proof about the displayed results.

## PREFER

- PySpark for distributed data and pandas for genuinely small data.
- Purpose-built functions for simple matching tasks and `ai.generate_response`
  when the prompt or output contract must be customized.
- Typed extraction or response formats for machine-consumed output.

## AVOID

- One setup cell claimed to work across every runtime and surface.
- Converting a large Spark DataFrame to pandas just to call AI Functions.
- Chat Completions for file-path inputs or unsupported Office files.
- Hiding failed, blocked, harmful, or unevaluated rows.
