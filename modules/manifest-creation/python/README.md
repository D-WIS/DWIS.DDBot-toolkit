# Python manifest creation

DWIS CONFIG converter with server-ready output by default, using the shared
`model-dwis-config/assets/DWISVocabulary.ttl` as the vocabulary authority.
Requires Python 3.11+ and `rdflib>=7.1,<8`; no .NET runtime is needed.
`uv run` installs the dependency declared in the script when necessary.

In this repository, the converter defaults to the shared skill asset. The copy bundled in
`model-dwis-config/scripts/manifest-tools/` defaults to that skill's `assets/` directory,
including when the skill directory is relocated or renamed. For a standalone distribution,
ship the script, license files, and a Turtle ontology, then supply `--ontology <path.ttl>`.
Input/output and explicit ontology paths are relative to the caller's working directory.

## Usage

From the repository root:

```bash
uv run modules/manifest-creation/python/manifest_creation.py input.dwis Provider Company
uv run modules/manifest-creation/python/manifest_creation.py input.dwis Provider Company output.json
uv run modules/manifest-creation/python/manifest_creation.py --input input.dwis --provider Provider --company Company --output output.json
```

A provisioned Python environment with `rdflib` can run the script directly with `python`.
Use `--ontology path/to/DWISVocabulary.ttl` to select an explicit ontology for either CLI or
`create_manifest(..., ontology_path=...)` for the Python API. Missing or malformed ontologies
cause an error; there is no fallback JSON vocabulary.

The named options have short aliases `-i`, `-p`, `-c`, and `-o`. Positional arguments fill
unset named options in input/provider/company/output order, as in the C# CLI. Quote
paths or names containing spaces. `-h`, `--help`, and `/?` show help.

Input extensions are unrestricted; `.dwis`, `.txt`, and extensionless CONFIG files are accepted.
The default output replaces the input extension with `.json`, or appends `.json` when there is
no extension. Input is UTF-8
(with or without a BOM); output is indented UTF-8 JSON. Success exits with status 0;
invalid input, argument errors, and read/write failures return a nonzero status.
Parsing completes before opening the output file, so parsing errors preserve an existing
output. An explicit output path can overwrite an existing file, but cannot be the input.

Example `input.dwis`:

```text
DynamicDrillingSignal:wobSignal
WOB:wobPoint
wobPoint HasDynamicValue wobSignal
wobPoint IsOfMeasurableQuantity ForceDrillingQuantity
```

## Server output (default)

The default CLI and `create_manifest(...)` produce the format verified against the
DDHub reference server. The CONFIG input is never changed.

- Every node has a nonempty `BrowseName`. Only explicitly assigned fields are emitted;
  unassigned inherited fields are omitted rather than sent with null values.
- Multiple declarations of one individual are merged into one node. The most specific
  compatible type becomes its primary type, and additional types become `BelongsToClass`
  references. Repeated references are deduplicated.
- Unassigned `DrillingSignal` individuals (including dynamic subclasses) become
  `ProvidedVariables`, written by the injecting client. A `HasValue` reference to one of
  these variables becomes `HasDynamicValue`. All references to a variable, including
  class and unit references, use `ProvidedVariables` consistently.
- An explicitly assigned static signal, such as `DrillingSignal:delay` followed by
  `delay.Value = 2`, stays a node with its literal `Value` field and `HasValue` relations.
  Explicit values on a dynamic signal are rejected instead of silently discarded.
- Provided variables default to scalar `double`. Use `--data-type float` (or `double`,
  `int`, `long`, `short`, `string`) to select another type, or
  `create_manifest(..., data_type="float")` in Python. The CONFIG does not specify a
  source OPC UA endpoint or runtime array dimensions; the converter does not invent them.
- `InjectedVariables` is empty: this mode creates local, client-written variables rather
  than external-server subscriptions. `ManifestName` is derived from the provider name.
- Sensor, location, class, physical quantity, and unit relations are retained. Injection
  success does not prove a particular server version applied every semantic relation;
  inspect the server references when these are required by a consumer.

The conversion assumes an unassigned signal will receive values at runtime. To preserve
the historical DTO projection instead, select `--format dto` or
`create_manifest(..., output_format="dto")`. DTO mode retains its null defaults,
external `InjectedVariables`, repeated declarations, and upstream reference behavior.
It exists for compatibility and pinned-library comparisons, not as the recommended
format for injection. Local vocabulary definitions retain the existing parser support.

### OPC UA invocation

The tested reference server declares `Inject.ManifestFile` as a **String array**.
Put the complete serialized manifest in its first element. With `asyncua`:

```python
result = await client.get_node("ns=2;s=DDHubServer").call_method(
    ua.NodeId.from_string("ns=2;s=Inject"),
    ua.Variant([json.dumps(manifest)], ua.VariantType.String),
)
```

Pass a `NodeId` object for the method: `asyncua` interprets a plain string method
argument as a browse path. A scalar String is rejected by this server with
`BadTypeMismatch`. Check both the UA status and the JSON result's `Success` value.

This converter checks syntax and vocabulary names, not full semantic consistency,
domains/ranges, or graph connectivity. Declare individuals before their references or
attribute assignments. Validate the CONFIG before conversion.

## Intentional input-handling fixes

The original C# entry point calls `FromLines` with its default `fromMD: true`, which
silently ignores ordinary CONFIG lines. Its `DWISInstance` also leaves the population
and reference collections uninitialized, causing recognized declarations to throw.
Those behaviors were reproduced with the project's pinned NuGet versions.

This tool implements the intended conversion with initialized collections and ordinary
CONFIG parsing. It additionally accepts `- ` list prefixes, blank/comment lines,
optional trailing semicolons, and fenced `dwis`, `config`, or `text` snippets. Invalid
lines fail with a line number instead of silently generating incomplete manifests.
Unclosed or unsupported fences are errors. Markdown prose surrounding snippets is not
supported. Attribute assignments are recognized before declarations so colons or equals
signs inside a literal value are preserved. Local attribute lists can be initialized
when first attached to a local noun.

## Sources and verification

The shared Turtle ontology supplies named `owl:Class` nouns, `rdfs:subClassOf`
inheritance, `owl:ObjectProperty` verbs, and `owl:DatatypeProperty` fields through
`rdfs:domain`, including `owl:unionOf` domains. OWL restriction classes are excluded.
Field names are sorted alphabetically within each class, followed by inherited fields;
multiple parents are traversed in name order and duplicate fields are emitted once.
RDF does not encode the C# attribute array order, so `Fields` order may differ.

The Turtle vocabulary intentionally takes precedence over the C# library version 1.0.172:
`ComputedState` inherits from `DrillingDataPoint` and has `IsValid`, and `Réaumur` uses its
correct Unicode spelling rather than the library snapshot's `RÃ©aumur`. Updating the TTL
updates both CONFIG modelling and Python manifest conversion without a second snapshot.

Conversion sources:

- [DWIS Vocabulary](https://github.com/D-WIS/DDHub-Semantic-Interoperability/tree/81a4245670dcfa189ce8406fe0f4a0ae27879987),
  `VocabularyParsing`, `TypedIndividual`, and `Noun.GetAllAttributes`, version 1.0.172.
  The adapted vocabulary parsing logic is covered by `LICENSE-DWIS-Vocabulary` (Apache 2.0).
- [DWIS API DTO](https://github.com/D-WIS/DWIS-Blackboard-Base/tree/1bfdaf53faae0db638a59af10b6c3791f03092cc),
  `ManifestFile.FromDWISInstance` and DTO defaults, version 2.2.32.
  Adapted conversion logic is covered by `LICENSE-DWIS-DTO` (MIT, copyright 2025 D-WIS).

`tests/manifest_creation/fixtures/<name>.json` files were generated by these exact NuGet
packages, using provider `Provider` and company `Company`. The reference harness lives
outside this module in [`tests/manifest_creation/harness`](../../../tests/manifest_creation/harness)
and only borrows the pinned packages; it initialized
`Population = new SimplePopulation()`, `Sentences = new SimpleSentenceCollection()`,
`ClassAssertions = new SimpleClassAssertionCollection()`, and
`ImplicitSentences = new SimpleImplicitSentenceCollection()`, then called
`VocabularyParsing.FromLines(lines, vocabulary, instance, fromMD: false)` followed by
`ManifestFile.FromDWISInstance`. This isolates the intended library conversion from the
entry-point issues above. JSON objects are compared structurally rather than by bytes.
The reference harness can export its library vocabulary for comparison. Live tests compare
shared vocabulary behavior and record the known TTL differences separately, including
`ComputedState` and its descendants. Comparisons normalize `Fields` order while preserving
other arrays and literal values. No JSON vocabulary snapshot is used at runtime.

Run the regression tests from the repository root:

```bash
uv run pytest -q tests/manifest_creation
```

The fixture-parity and behavior tests need pytest, but neither .NET nor network access.
Live differential tests are skipped by default. Add `--run-reference` to enable them;
SDK, restore, build, timeout, or conversion failures then fail the suite. The legacy
`MANIFEST_CREATION_REFERENCE=require` environment variable also enables the same strict mode.
See the [verification guide](../../../tests/manifest_creation/README.md) for commands and
fixture regeneration.
