"""Exercise real UA calls against an isolated, ephemeral test server."""

import asyncio
import importlib.util
import json
from pathlib import Path

import pytest
from asyncua import Server, ua, uamethod

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "modules/manifest-injection/python/invoke_manifest.py"
SPEC = importlib.util.spec_from_file_location("invoke_manifest_tool", SCRIPT)
tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tool)


@pytest.mark.parametrize("response", ["success", "false", "invalid_json", "missing_node"])
def test_custom_method_ids_string_array_and_result_validation(response):
    async def run():
        server = Server()
        await server.init()
        server.set_endpoint("opc.tcp://127.0.0.1:0/")
        ns = await server.register_namespace("urn:test:manifest-injection")
        parent = await server.nodes.objects.add_object(ua.NodeId("CustomParent", ns), "Parent")
        variable = await parent.add_variable(ua.NodeId("Pressure", ns), "Pressure", 0.0)
        calls = []

        @uamethod
        def invoke(parent_id, documents):
            calls.append((parent_id, documents))
            if response == "invalid_json":
                return "not JSON"
            result = {
                "Success": response != "false",
                "ProvidedVariables": [
                    {
                        "ManifestItemID": "pressure",
                        "InjectedID": {
                            "ID": "Missing" if response == "missing_node" else "Pressure",
                            "NameSpaceIndex": ns,
                        },
                    }
                ],
            }
            return json.dumps(result)

        arg = ua.Argument(Name="ManifestFile", DataType=ua.NodeId(ua.ObjectIds.String), ValueRank=0)
        await parent.add_method(
            ua.NodeId("CustomInject", ns), "Invoke", invoke, [arg], [ua.VariantType.String]
        )
        async with server:
            endpoint = f"opc.tcp://127.0.0.1:{server.bserver.port}/"
            args = dict(
                endpoint=endpoint,
                object_id=parent.nodeid.to_string(),
                method_id=ua.NodeId("CustomInject", ns).to_string(),
            )
            manifest = {"Provider": {"Name": "test"}}
            if response == "success":
                result = await tool.invoke_manifest(manifest, **args)
                assert result["Success"] is True
                assert (
                    result["ProvidedVariables"][0]["InjectedID"]["ID"] == variable.nodeid.Identifier
                )
            else:
                expected = {
                    "false": "did not report injection success",
                    "invalid_json": "Expecting value",
                    "missing_node": "cannot read",
                }[response]
                with pytest.raises(ValueError, match=expected):
                    await tool.invoke_manifest(manifest, **args)
            assert len(calls) == 1
            assert calls[0][0] == parent.nodeid
            assert calls[0][1] == [json.dumps(manifest)]

    asyncio.run(run())


def test_cli_forwards_custom_parameters_and_saves_result(tmp_path, monkeypatch, capsys):
    source, output = tmp_path / "manifest.json", tmp_path / "result.json"
    source.write_text('{"Provider":{"Name":"demo"}}')
    seen = {}

    async def invoke(manifest, **kwargs):
        seen.update(kwargs)
        assert manifest["Provider"]["Name"] == "demo"
        return {"Success": True}

    monkeypatch.setattr(tool, "invoke_manifest", invoke)
    assert (
        tool.main(
            [
                "--input",
                str(source),
                "--output",
                str(output),
                "--endpoint",
                "opc.tcp://example:1234/",
                "--object-id",
                "ns=8;s=Parent",
                "--method-id",
                "ns=8;s=Inject2",
                "--timeout",
                "5",
            ]
        )
        == 0
    )
    assert seen == {
        "endpoint": "opc.tcp://example:1234/",
        "object_id": "ns=8;s=Parent",
        "method_id": "ns=8;s=Inject2",
        "timeout": 5.0,
    }
    assert json.loads(output.read_text()) == {"Success": True}
    assert json.loads(capsys.readouterr().out)["Success"] is True
    assert json.loads(source.read_text())["Provider"]["Name"] == "demo"


def test_cli_rejects_bad_input_before_connecting(tmp_path, monkeypatch, capsys):
    source = tmp_path / "bad.json"
    source.write_text("invalid JSON")

    async def unexpected(*args, **kwargs):
        pytest.fail("Should not connect for invalid input")

    monkeypatch.setattr(tool, "invoke_manifest", unexpected)
    assert tool.main(["--input", str(source)]) == 1
    assert "Error:" in capsys.readouterr().err
    assert tool.main(["--input", str(source), "--output", str(source)]) == 1
    assert source.read_text() == "invalid JSON"


def test_bundled_script_matches_standalone():
    bundled = ROOT / "model-dwis-config/scripts/manifest-tools/invoke_manifest.py"
    assert SCRIPT.read_bytes() == bundled.read_bytes()


@pytest.mark.parametrize(
    "mode", ["auto", "ambiguous", "wrong_signature", "method_only", "object_only"]
)
def test_discovery_checks_name_signature_and_parent_without_guessing(mode):
    async def run():
        server = Server()
        await server.init()
        server.set_endpoint("opc.tcp://127.0.0.1:0/")
        ns = await server.register_namespace("urn:test:discovery")
        parent = await server.nodes.objects.add_object(ua.NodeId("UnexpectedParent", ns), "Service")
        calls = []

        @uamethod
        def inject(parent_id, documents):
            calls.append(documents)
            return json.dumps({"Success": True})

        signature = ua.Argument(
            Name="Manifest",
            DataType=ua.NodeId(ua.ObjectIds.String),
            ValueRank=-1 if mode == "wrong_signature" else 0,
        )
        method = await parent.add_method(
            ua.NodeId("UnpredictableID", ns),
            "Inject Manifest",
            inject,
            [signature],
            [ua.VariantType.String],
        )
        if mode == "ambiguous":
            await parent.add_method(
                ua.NodeId("OtherID", ns),
                "InjectManifest",
                inject,
                [signature],
                [ua.VariantType.String],
            )
        async with server:
            endpoint = f"opc.tcp://127.0.0.1:{server.bserver.port}/"
            kwargs = {"endpoint": endpoint}
            if mode == "method_only":
                kwargs["method_id"] = method.nodeid.to_string()
            if mode == "object_only":
                kwargs["object_id"] = parent.nodeid.to_string()
            if mode in ("ambiguous", "wrong_signature"):
                with pytest.raises(
                    ValueError, match="Multiple injection" if mode == "ambiguous" else "No matching"
                ):
                    await tool.invoke_manifest({"test": True}, **kwargs)
                assert calls == []
            else:
                assert await tool.invoke_manifest({"test": True}, **kwargs) == {"Success": True}
                assert calls == [[json.dumps({"test": True})]]

    asyncio.run(run())
