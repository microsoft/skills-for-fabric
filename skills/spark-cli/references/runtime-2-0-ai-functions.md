# AI Functions on Fabric Runtime 2.0

Use this temporary setup for AI Functions in
[Fabric Runtime 2.0](https://learn.microsoft.com/en-us/fabric/data-engineering/runtime-2-0#enable-runtime-20)
with Spark 4.1. Start a fresh PySpark notebook session, meet the
[AI Functions prerequisites](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/overview#prerequisites),
and choose the setup that matches the DataFrame API.

Before generating a user's notebook, replace the placeholders below by resolving
`selected_model` and `selected_reasoning_effort` from the current
[billing table](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/billing#language-models)
and the selected API's configuration page. Explain any higher-cost choice for
complex work; `"low"` is the documented workaround baseline, not a requirement
for every workload. Define both values in each setup cell, after any Python
restart, and retain the API-specific temperature reset.

## pandas

Run this in a separate first cell; `%pip` restarts Python:

```python
%pip install -q nest_asyncio
```

Then configure AI Functions:

```python
import synapse.ml.aifunc as aifunc

selected_model = "<deployment from current billing table>"
selected_reasoning_effort = "<supported effort for this workload>"

aifunc.default_conf.model_deployment_name = selected_model
aifunc.default_conf.reasoning_effort = selected_reasoning_effort
aifunc.default_conf.temperature = None
```

For scheduled or pipeline runs, publish `nest-asyncio` in the attached
[Fabric environment](https://learn.microsoft.com/en-us/fabric/data-engineering/environment-manage-library#add-a-library-from-a-public-python-repository)
instead of installing it with `%pip`.

## PySpark

No additional package installation is required:

```python
import synapse.ml.spark.aifunc as aifunc

selected_model = "<deployment from current billing table>"
selected_reasoning_effort = "<supported effort for this workload>"

aifunc.default_conf.set_deployment_name(selected_model)
aifunc.default_conf.set_reasoning_effort(selected_reasoning_effort)
aifunc.default_conf.reset_temperature()
```

Keep these settings at the start of each Runtime 2.0 session until the runtime
package update removes the workaround. For the complete temporary guidance, see
[AI Functions in Fabric Runtime 2.0 with Spark 4.1](https://learn.microsoft.com/en-us/fabric/data-science/ai-functions/runtime-2-0-workarounds).
