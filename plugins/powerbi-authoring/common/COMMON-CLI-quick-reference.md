# COMMON-CLI: Quick Reference

> **Read `common/COMMON-CLI.md` first.** It holds the rules and context that apply here; this file only adds detail.

## Contents

- [Quick Reference](#quick-reference)
- [`az rest` Template](#az-rest-template)
- [Token Audience ↔ CLI Tool Matrix](#token-audience--cli-tool-matrix)

## Quick Reference

### `az rest` Template

Every Fabric REST API call follows this pattern:

```bash
# For requests with a JSON body, write it to a temp file first:
cat > /tmp/body.json << 'EOF'
{"key": "value"}
EOF

az rest \
  --method {get|post|put|patch|delete} \
  --resource "https://api.fabric.microsoft.com" \
  --url "https://api.fabric.microsoft.com/v1/{path}" \
  --headers "x-ms-fabric-skill=$SKILL_NAME" \
  [--body @/tmp/body.json] \
  [--query "jmesPathExpression"] \
  [--output {json|table|tsv}]
```

**Never omit `--resource`** for Fabric API calls. This is the single most
common mistake and produces a cryptic "Can't derive appropriate Azure AD
resource" error.

**Always include `--headers "x-ms-fabric-skill=$SKILL_NAME"`** on Fabric API
calls, where `$SKILL_NAME` is the `name:` value from your `SKILL.md` frontmatter
— assign it (`SKILL_NAME="<your-skill-name>"`) before the call, or inline the
literal name; an unset variable expands to empty and loses the attribution
(see [§ Skill Attribution Header](COMMON-CLI.md#skill-attribution-header--x-ms-fabric-skill-required-on-every-fabric-api-call)). It enables per-skill health and usage telemetry.

### Token Audience ↔ CLI Tool Matrix

| Access Target | Audience for `--resource` | Primary CLI Tool |
|---|---|---|
| Fabric REST API | `https://api.fabric.microsoft.com` | `az rest` |
| OneLake (DFS/Blob) | `https://storage.azure.com` | `curl` |
| SQL / TDS | `https://database.windows.net` | `sqlcmd -G` |
| Power BI / XMLA | `https://analysis.windows.net/powerbi/api` | `curl` or dedicated tools |
| KQL / Kusto | `https://kusto.kusto.windows.net` (or per-cluster URI) | `curl` |
| Azure Resource Manager | `https://management.azure.com` | `az rest` (native) |
