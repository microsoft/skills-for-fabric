# Variable-backed data source references

Use after `../authoring.md` with each resolved data source's adapter, including
connections for external services. Capability questions need only
[Capabilities](#capabilities), not library discovery or value resolution.

## Contents

- [Capabilities](#capabilities)
- [Required information](#required-information)
- [Resolve the library and variable](#resolve-the-library-and-variable)
- [Build the definition](#build-the-definition)
- [Verify the saved definition](#verify-the-saved-definition)
- [References](#references)

## Capabilities

Variable Library references parameterize supported Map items and connections
through `dataSources[].item` or `dataSources[].connection`, where the selected
schema permits `ItemReferenceOrVar` / `ConnectionReferenceOrVar`. They are not
`type: "variable"` layers and do not enable arbitrary connectors.

Rendering capabilities and limits come from the resolved target's adapter.
General Variable Library consumer lists do not establish Map support; check
the selected Map schema and report service rejection rather than substituting
literal IDs. Planning replies describe these checks without claiming verified
resolution, access or rendering.

## Required information

Resolve the following from the request, existing definition or scoped discovery;
this is not a questionnaire for the user.

| Information | Required when | How to resolve it |
|---|---|---|
| Workspace and library | Referencing a library variable | Use the Map's workspace and the library identified by the expression or supplied name; otherwise discover the existing library. |
| Variable | Adding or changing a variable-backed reference | Use the expression or supplied library/variable names; do not require both. If only the library is known, present compatible variable names without unrelated values. |

Use focused clarification in `authoring.md` only for an
unresolved value or choice. Resolve the target through the variable, not by
asking the user for its item or connection ID. The target's adapter owns any
requested file, entity, query, resource or styling choices.

## Resolve the library and variable

Load and follow `variable-library-cli` in **consumption** mode for the library
side of the reference. Use its definition retrieval guidance and the
ITEM-DEFINITIONS-CORE VariableLibrary contract for read-only retrieval and
decoding. Read the active value set using its item-state read guidance.
These references are indexed in `SKILL.md`.
Use only the read-only portions of these workflows; Map authoring owns the
consumer definition and does not authorize library changes.

Map-specific requirements:

- Check that the selected Map schema accepts the variable-backed reference
  branch. Follow shared schema resolution; do not migrate implicitly.
- Resolve the variable's declared type and effective value using the current
  active set's override or documented default. Missing/unreadable active sets
  are not defaults, and file order does not select the active set.
- Use the current active set without asking the user to select or confirm it.
  Resolve other value sets or deployment contexts only when explicitly requested;
  evidence for one context does not establish the others.
- An item-reference variable must resolve to `workspaceId` plus `itemId`; a
  connection-reference variable must resolve to `connectionId`. A String
  containing a GUID is not a typed reference. Use the published variable type
  contract rather than guessing casing.
- Pass the resolved target to its data source adapter for identity, access and
  requested layer resolution. Keep that adapter's boundaries; a connection
  variable does not authorize direct provider queries.

If any reference resolution or validation fails, report the failure and stop.
Do not create the Map or save changes to an existing Map.

Resolve only requested variables; never print unrelated values or credentials.
Map work does not authorize creating/editing libraries, variables, connections
or active value sets.

## Build the definition

Use verified names and documented escaping in `$(/**/LibraryName/VariableName)`.
Preserve the expression; do not replace it with the resolved item or connection
ID. In PowerShell, use single-quoted strings or here-strings so `$()` is not
evaluated.

Select the schema's item or connection branch for each data-source entry:

| Definition element | Location / value |
|---|---|
| Item-backed reference | `dataSources[].item` contains the item-reference variable expression |
| Connection-backed reference | `dataSources[].connection` contains the connection-reference variable expression |
| Data-source identity | `dataSources[].datasourceId` is unique and stable |
| Layer-source link | `layerSources[].datasourceId` references the matching data-source ID |
| Layer-settings link | `layerSettings[].sourceId` references the layer-source ID, not the data-source ID |

Follow the target adapter for layer configuration, including file paths,
connection resource IDs and KQL parts. Parameterize those properties only where
the selected schema permits it.

Use shared schema validation in `authoring.md`. A valid
expression pattern or `varRef` annotation does not establish the effective
target or runtime type; resolve the reference before writing.

## Verify the saved definition

Follow shared verification and reporting in `authoring.md`
for definition readback and preservation checks. Confirm:

- the saved data-source reference still uses the variable expression;
- data-source IDs and layer links retain the intended reference;
- the target adapter's source-specific properties were preserved;
- the active value set and effective target did not change during the operation;
  report changes as target mismatches, not stable resolution.

## References

- [Map schema versions](https://github.com/microsoft/json-schemas/tree/main/fabric/item/map/definition)
- [Item reference schema](https://developer.microsoft.com/json-schemas/fabric/common/itemReference/1.0.0/schema.json)
- [Connection reference schema](https://developer.microsoft.com/json-schemas/fabric/common/connectionReference/1.0.0/schema.json)
- [Variable expression schema](https://developer.microsoft.com/json-schemas/fabric/common/variableReference/1.0.0/schema.json)
- [Variable Library overview and value sets](https://learn.microsoft.com/fabric/cicd/variable-library/variable-library-overview)
- [Item reference variables](https://learn.microsoft.com/fabric/cicd/variable-library/item-reference-variable-type)
- [Connection reference variables](https://learn.microsoft.com/fabric/cicd/variable-library/connection-reference-variable-type)
- [Variable Library APIs](https://learn.microsoft.com/fabric/cicd/variable-library/automate-variable-library)
- [Variable Library definition](https://learn.microsoft.com/rest/api/fabric/articles/item-management/definitions/variable-library-definition)
