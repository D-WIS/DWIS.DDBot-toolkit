# Manifest tools

Convert a final, validated DWIS CONFIG file into a separate manifest JSON, or inject an
existing manifest into a DDHub OPC UA server when requested.
Input CONFIG extensions are unrestricted, including `.dwis`.
Load this guide only when manifest conversion or injection is requested.
Conversion requires provider and company names. The input CONFIG is preserved.

## Conversion workflow

1. Reuse the final validated, annotated CONFIG as input without modifying it. Obtain provider
   and company names from the user or existing context; do not invent them. In non-interactive
   mode, report missing required metadata without blocking CONFIG delivery.
2. Derive the converter path as `<skill-root>/scripts/manifest-tools/manifest_creation.py`.
   Reuse `<ontology-path>` from the skill's shared `assets/DWISVocabulary.ttl`; there is no
   separate JSON vocabulary. Confirm the script, ontology, input, and separate JSON output
   resolve within `<cwd>` using the skill's existing path-boundary rules.
3. Use the preflight-selected runtime and `UV_CACHE_DIR`. The converter's inline metadata
   declares `rdflib`, already required by the toolkit. Pass the final CONFIG directly to the
   converter with an explicit ontology and an output path distinct from both CONFIG and
   ontology, as shown under Usage. Input extensions are unrestricted, including `.dwis`.
4. Return the manifest JSON path on success. If conversion fails, report the error and preserve
   the validated CONFIG; do not change its semantics merely to satisfy the converter.
5. In interactive mode, after successful conversion, ask in the same response: "Would you like
   to inject this manifest into DDHub?" If injection was already requested, continue directly
   with the injection workflow. Reuse a known endpoint; obtain it when needed rather than
   asking for details already supplied. In non-interactive mode, omit this follow-up and inject
   only when explicitly requested. Offer injection only if conversion actually ran and succeeded
   in the current workflow; do not offer it when conversion was skipped or failed.

## Injection workflow

- Inject only when requested. Use an existing manifest directly; CONFIG generation and the
  ontology/example preflight are not needed for injection-only work. Resolve the skill root
  and local paths using the skill's existing boundary rules.
- Use the user's endpoint or one already established in the session. Reuse supplied details;
  obtain missing required details in interactive mode or report them in non-interactive mode.
  `localhost` refers to the machine running the client, and an endpoint is not a local file path.
- Use the bundled injection client described below with the selected runtime/cache. Its inline
  metadata declares `asyncua`; report dependency and connection failures directly.
- Report the result path when requested, node/variable counts, and actual NodeIds from the
  returned mappings. Node existence alone does not verify every semantic relation or imply
  values are updating.
- After a failed or timed-out injection, report the error and inspect readable server state
  before retrying: the call may already have changed the server. Do not automatically retry,
  delete providers, or restart the server as part of injection.

## Usage

From the skill root, using the runtime and cache established by the skill preflight:

```bash
uv run scripts/manifest-tools/manifest_creation.py \
  --ontology assets/DWISVocabulary.ttl \
  --input input.dwis --provider "Provider" --company "Company" --output manifest.json
```

Requires Python 3.11+ and `rdflib`, declared in the script's inline dependency metadata.
The default ontology is the skill's [DWISVocabulary.ttl](../../assets/DWISVocabulary.ttl).
Explicit paths are relative to the caller's working directory. Use `--help` for all options.

## Conversion behavior

- The default `server` format creates nonempty browse names, omits unassigned fields,
  merges multiple types per individual, and represents extra types with class assertions.
- Unassigned drilling signals become client-written `ProvidedVariables` (scalar `double`
  by default). `HasValue` targeting such a variable becomes `HasDynamicValue`, and all
  references use the variable's actual namespace alias. Explicit static `Value` assignments
  remain static nodes. Assigned dynamic values are rejected to avoid data loss.
- Use `--data-type float` (or `double`, `int`, `long`, `short`, `string`) for another scalar
  runtime type. Array dimensions and external OPC UA source bindings are not inferred.
- `--format dto` explicitly selects the historical upstream DTO projection for compatibility;
  it is not the recommended injection format. Default CLI invocations need no extra flags.
- Classes, inheritance, relations, and attribute names come from the shared TTL ontology.
  Blank lines, `# intent` comments, and supported CONFIG code fences are accepted.
- Declare individuals before references and attribute assignments. CONFIG validation remains
  a separate step. Conversion errors preserve an existing manifest and the CONFIG input.
- The tested DDHub `Inject` method accepts a **String array** containing one complete JSON
  document, not a scalar String. In UaExpert, set the array length to 1 and paste into its
  first element. For `asyncua`, pass the method as a `ua.NodeId`, and the argument as
  `ua.Variant([json_text], ua.VariantType.String)`.
- Injection success alone does not prove every semantic relation was applied by a server;
  inspect unit and physical quantity references when downstream consumers require them.

## Sources and licenses

Adapted parsing logic comes from [DWIS Vocabulary 1.0.172](https://github.com/D-WIS/DDHub-Semantic-Interoperability/tree/81a4245670dcfa189ce8406fe0f4a0ae27879987)
(`VocabularyParsing`, `TypedIndividual`, `Noun.GetAllAttributes`), covered by
[LICENSE-DWIS-Vocabulary](LICENSE-DWIS-Vocabulary) (Apache 2.0).
Manifest conversion and DTO defaults come from [DWIS API DTO 2.2.32](https://github.com/D-WIS/DWIS-Blackboard-Base/tree/1bfdaf53faae0db638a59af10b6c3791f03092cc)
(`ManifestFile.FromDWISInstance`), covered by [LICENSE-DWIS-DTO](LICENSE-DWIS-DTO) (MIT).
Vocabulary data is read from the skill's TTL at runtime.

## Invoke the server

After conversion, use the bundled injection client when server injection is requested:

```bash
uv run scripts/manifest-tools/invoke_manifest.py \
  --input manifest.json \
  --endpoint opc.tcp://localhost:48030/ \
  --object-id 'ns=2;s=DDHubServer' \
  --method-id 'ns=2;s=Inject' \
  --output injection-result.json
```

Only `--input` is required. The endpoint shown above is the default; `--object-id`
and `--method-id` are optional overrides and are discovered when omitted. Discovery
looks for names such as `Inject` or `InjectManifest` and verifies their String[] input
and JSON String output signature. Multiple matches cause an error rather than an
arbitrary choice. `--output` is optional. The script declares its own `asyncua` dependency.
It sends String[], checks `Success`, and verifies the returned node mappings.
The chosen method must follow the DDHub Inject signature. It never retries or restarts
servers. `--timeout` sets the request timeout in seconds (default 30).
