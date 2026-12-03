# Dataflow Gen2 AI Prompt — knowledge only

Dataflow Gen2 (CI/CD) exposes `FabricAI.Prompt` in Power Query M: it sends a text
instruction and optional context to an AI model and returns text. This skill
mentions that surface for awareness only; it does not provide an AI Prompt
authoring, preview, persistence, refresh, or execution workflow.

For current syntax, availability, connection/privacy requirements, limitations,
and billing, consult Microsoft Learn:

- [FabricAI.Prompt M reference](https://learn.microsoft.com/en-us/powerquery-m/fabricai-prompt)
- [Fabric AI Prompt in Dataflow Gen2](https://learn.microsoft.com/en-us/fabric/data-factory/dataflow-gen2-ai-functions)

Ordinary Dataflow definition inspection and lifecycle guidance remain in their
existing modes. Implemented AI Functions workflows belong to `spark-cli` for
pandas/PySpark and `sqldw-cli` for Warehouse T-SQL; their APIs are not Power Query M.
