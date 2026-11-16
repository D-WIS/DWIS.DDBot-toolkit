# Manifest injection

Invoke a DDHub injection method with an existing manifest JSON file. The Python
implementation is in [`python/invoke_manifest.py`](python/invoke_manifest.py).
The installable skill bundles an identical script at
`model-dwis-config/scripts/manifest-tools/invoke_manifest.py`.

```bash
uv run modules/manifest-injection/python/invoke_manifest.py \
  --input manifest.json \
  --endpoint opc.tcp://localhost:48030/ \
  --object-id 'ns=2;s=DDHubServer' \
  --method-id 'ns=2;s=Inject' \
  --output injection-result.json
```

Requires Python 3.11+ and `asyncua>=1.1,<3`, declared in the script's inline metadata.
Run directly with Python when these dependencies are already installed. Only `--input` is required. The endpoint defaults to `opc.tcp://localhost:48030/`,
and `--timeout` defaults to 30 seconds. Both NodeId arguments are optional overrides.
Quote NodeIds in shell commands because they contain semicolons.

The selected method must accept one String array containing the complete manifest JSON,
and return one JSON document (a String or a one-element String array) with `Success: true`.
This is a configurable manifest-injection client, not a client for arbitrary method signatures.
It uses an anonymous session with no message security, matching the local demo server.
`localhost` means the host running this script.

The script checks the UA status and the JSON success flag, then reads back every node in
the returned mappings. The result JSON goes to stdout and optionally `--output`.
Failures go to stderr with exit code 1; the input is preserved. NodeIds are taken from
the returned mappings, so the client does not assume variable namespace indexes.
Node existence does not verify every semantic relation or initialize signal values.

Injection mutates the server. The script calls once, without retrying or restarting the
server. After a timeout or verification failure, check server state before retrying.
There are no automatic retries because a call might have changed the server already.

For the full demo, convert CONFIG with the manifest-creation module first, inspect the
manifest, then run this command. The same module can be invoked by an agent with the
endpoint, parent object, method, and manifest path supplied by the user.

## Automatic method discovery

The usual invocation needs no NodeIds:

```bash
uv run modules/manifest-injection/python/invoke_manifest.py \
  --input manifest.json --endpoint opc.tcp://localhost:48030/
```

Without `--method-id`, the script searches application objects breadth first, up to
five object levels and 1,000 visited objects. It recognizes names such as `Inject`,
`InjectManifest`, and `Inject Manifest`, and checks for one String[] input and one
String or String[] output. The first depth with matches must have exactly one candidate;
ambiguity fails before any method call. It does not choose the first arbitrary match.

Supply `--object-id` alone to restrict discovery to that object's direct methods.
Supply `--method-id` alone to discover its unique parent object. Supply both to bypass
discovery. Methods with another signature require a different client.
