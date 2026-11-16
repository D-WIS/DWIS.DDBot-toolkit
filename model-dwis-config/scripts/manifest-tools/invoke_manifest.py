#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["asyncua>=1.1,<3"]
# ///
"""Invoke a DDHub manifest injection method and verify the returned node mappings."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import re
import sys

from asyncua import Client, ua


async def resolve_method(client, object_id=None, method_id=None):
    """Resolve explicit IDs or discover one matching manifest method near Objects."""
    if method_id:
        method = client.get_node(ua.NodeId.from_string(method_id))
        if object_id:
            return ua.NodeId.from_string(object_id), method.nodeid
        refs = await method.get_references(
            refs=ua.ObjectIds.HierarchicalReferences, direction=ua.BrowseDirection.Inverse
        )
        parents = {
            r.NodeId.to_string(): r.NodeId for r in refs if r.NodeClass == ua.NodeClass.Object
        }
        if len(parents) != 1:
            raise ValueError("Method has no unique parent object; specify --object-id.")
        return next(iter(parents.values())), method.nodeid

    async def matches(node, ref):
        names = [ref.BrowseName.Name or "", ref.DisplayName.Text or ""]
        names = [re.sub(r"[^a-z0-9]", "", name.casefold()) for name in names]
        if not any(
            name == "inject"
            or (name.startswith("inject") and "manifest" in name)
            or name == "manifestinject"
            for name in names
        ):
            return False
        try:
            inputs = await (await node.get_child("0:InputArguments")).read_value()
            outputs = await (await node.get_child("0:OutputArguments")).read_value()
        except ua.UaStatusCodeError as error:
            if error.code in (ua.StatusCodes.BadNoMatch, ua.StatusCodes.BadNodeIdUnknown):
                return False
            raise
        return (
            isinstance(inputs, list)
            and len(inputs) == 1
            and inputs[0].DataType == ua.NodeId(ua.ObjectIds.String)
            and inputs[0].ValueRank in (0, 1)
            and isinstance(outputs, list)
            and len(outputs) == 1
            and outputs[0].DataType == ua.NodeId(ua.ObjectIds.String)
            and outputs[0].ValueRank in (-1, 0, 1)
        )

    level = (
        [client.get_node(ua.NodeId.from_string(object_id))] if object_id else [client.nodes.objects]
    )
    visited = set()
    for _ in range(1 if object_id else 5):
        next_level, candidates = [], {}
        for parent in level:
            key = parent.nodeid.to_string()
            if key in visited:
                continue
            visited.add(key)
            if len(visited) > 1000:
                raise ValueError("Discovery limit reached; specify --object-id and --method-id.")
            for ref in await parent.get_children_descriptions():
                child = client.get_node(ref.NodeId)
                if ref.NodeClass == ua.NodeClass.Method and await matches(child, ref):
                    candidates[(key, child.nodeid.to_string())] = (parent.nodeid, child.nodeid)
                elif ref.NodeClass == ua.NodeClass.Object and ref.NodeId.NamespaceIndex != 0:
                    next_level.append(child)
        if len(candidates) == 1:
            return next(iter(candidates.values()))
        if len(candidates) > 1:
            options = "; ".join(f"object={p}, method={m}" for p, m in candidates)
            raise ValueError(f"Multiple injection methods found: {options}; specify --method-id.")
        level = next_level
        if not level:
            break
    raise ValueError("No matching String[] manifest injection method found; specify --method-id.")


async def invoke_manifest(
    manifest: dict,
    *,
    endpoint: str = "opc.tcp://localhost:48030/",
    object_id: str | None = None,
    method_id: str | None = None,
    timeout: float = 30.0,
) -> dict:
    """Send one manifest as String[], check Success, and read back mapped nodes.

    The configurable method must implement the DDHub Inject contract. This function
    performs one call and never retries a mutation after a timeout or failed response.
    """
    if not isinstance(manifest, dict):
        raise ValueError("Manifest JSON must be an object.")
    if not endpoint.startswith("opc.tcp://"):
        raise ValueError("Endpoint must start with opc.tcp://.")
    if timeout <= 0:
        raise ValueError("Timeout must be positive.")
    for value in (object_id, method_id):
        if value is not None:
            ua.NodeId.from_string(value)
    async with Client(endpoint, timeout=timeout) as client:
        parent, method = await resolve_method(client, object_id, method_id)
        request = ua.CallMethodRequest(
            ObjectId=parent,
            MethodId=method,
            InputArguments=[ua.Variant([json.dumps(manifest)], ua.VariantType.String)],
        )
        result = (await client.uaclient.call([request]))[0]
        if not result.StatusCode.is_good():
            details = ", ".join(status.name for status in result.InputArgumentResults)
            raise ValueError(
                f"Method failed: {result.StatusCode.name}"
                + (f"; input arguments: {details}" if details else "")
            )
        if len(result.OutputArguments) != 1:
            raise ValueError("Method returned no single injection result; inspect the server.")
        payload = result.OutputArguments[0].Value
        if isinstance(payload, list):
            if len(payload) != 1:
                raise ValueError("Expected one JSON document in the result array.")
            payload = payload[0]
        if not isinstance(payload, str):
            raise ValueError("Injection result must be a JSON string.")
        data = json.loads(payload)
        if not isinstance(data, dict) or data.get("Success") is not True:
            raise ValueError(f"Server did not report injection success: {payload}")
        for group in ("InjectedNodes", "ProvidedVariables", "InjectedVariables"):
            for entry in data.get(group) or []:
                ident = entry["InjectedID"]
                node_id = ua.NodeId(ident["ID"], ident["NameSpaceIndex"])
                try:
                    await client.get_node(node_id).read_node_class()
                except Exception as error:
                    raise ValueError(
                        f"Injection reported success, but cannot read {node_id.to_string()}: {error}"
                    ) from error
        return data


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", "-i", required=True, type=Path, help="manifest JSON file")
    parser.add_argument("--endpoint", default="opc.tcp://localhost:48030/")
    parser.add_argument("--object-id", help="parent object NodeId (default: discover)")
    parser.add_argument(
        "--method-id", help="injection method NodeId (default: discover Inject/InjectManifest)"
    )
    parser.add_argument("--timeout", type=float, default=30.0, help="UA request timeout in seconds")
    parser.add_argument("--output", "-o", type=Path, help="save the server's injection result JSON")
    args = parser.parse_args(argv)
    try:
        if args.output and args.output.resolve() == args.input.resolve():
            raise ValueError("Result output must differ from the input manifest.")
        if args.output and args.output.exists() and args.output.samefile(args.input):
            raise ValueError("Result output must differ from the input manifest.")
        if args.output and not args.output.parent.is_dir():
            raise ValueError("Result output directory does not exist.")
        manifest = json.loads(args.input.read_text(encoding="utf-8-sig"))
        result = asyncio.run(
            invoke_manifest(
                manifest,
                endpoint=args.endpoint,
                object_id=args.object_id,
                method_id=args.method_id,
                timeout=args.timeout,
            )
        )
        serialized = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.write_text(serialized, encoding="utf-8")
        print(serialized, end="")
        return 0
    except Exception as error:
        detail = str(error) or type(error).__name__
        print(f"Error: {detail}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
