#!/usr/bin/env python3
"""Tests for unire-comfy, run against the mock ComfyUI server in tests/mock_comfy.py.

Run with: python3 -m unittest discover -s comfy-ui/tests   (from the repo root)
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

import mock_comfy
from comfyaddon import client as client_mod
from comfyaddon import config, workflows


class ClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = mock_comfy.serve(0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.client = client_mod.ComfyClient(cls.base, timeout=5.0)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_status(self):
        stats = self.client.system_stats()
        self.assertEqual(stats["system"]["comfyui_version"], "0.0-mock")
        self.assertEqual(len(stats["devices"]), 1)

    def test_queue_prompt_history_interrupt(self):
        prompt_id = self.client.queue_prompt(
            {
                "3": {
                    "class_type": "EmptyLatentImage",
                    "inputs": {"width": 64, "height": 64, "batch_size": 1},
                }
            },
            client_id="test",
        )
        self.assertTrue(prompt_id.startswith("prompt-"))
        entry = self.client.wait_for_prompt(prompt_id, timeout=5.0)
        self.assertEqual(entry["status"]["status_str"], "success")
        history = self.client.history()
        self.assertIn(prompt_id, history)
        self.client.interrupt()
        self.assertEqual(self.client.queue()["queue_pending"], [])

    def test_queue_prompt_rejects_invalid_nodes(self):
        mock_comfy.STATE["queue"].clear()
        # The mock always answers node_errors {} , so emulate a rejection by
        # checking the client raises when the response lacks prompt_id.
        original = self.client._json
        self.client._json = lambda *a, **k: {"node_errors": {"5": {"errors": []}}}
        with self.assertRaises(client_mod.ComfyError):
            self.client.queue_prompt({"x": {}}, client_id="t")
        self.client._json = original

    def test_upload_and_view(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
            handle.write(b"\x89PNG fake image bytes")
            name = handle.name
        try:
            result = self.client.upload_image(name)
            self.assertEqual(result["name"], Path(name).name)
            blob = self.client.view(result["name"], "", "input")
            self.assertEqual(blob, b"\x89PNG fake image bytes")
        finally:
            os.unlink(name)

    def test_object_info_and_validate(self):
        object_info = self.client.object_info()
        self.assertIn("KSampler", object_info)
        workflow = workflows.load("txt2img")
        self.assertEqual(workflows.validate_against(workflow, object_info), [])
        workflow["5"]["class_type"] = "NoSuchNode"
        problems = workflows.validate_against(workflow, object_info)
        self.assertEqual(len(problems), 1)
        self.assertIn("NoSuchNode", problems[0])

    def test_watch_streams_events_and_finishes(self):
        events = []
        result = self.client.watch(
            "test-client",
            lambda kind, data: events.append((kind, data)),
            timeout=5.0,
            prompt_id="prompt-1",
        )
        self.assertEqual(result["state"], "done")
        kinds = [kind for kind, _ in events]
        self.assertIn("execution_start", kinds)
        self.assertIn("progress", kinds)
        self.assertIn("executing", kinds)

    def test_unreachable_server_gives_clear_error(self):
        bad = client_mod.ComfyClient("http://127.0.0.1:1", timeout=1.0)
        with self.assertRaises(client_mod.ComfyError) as caught:
            bad.system_stats()
        self.assertIn("cannot reach ComfyUI", str(caught.exception))


class WorkflowTests(unittest.TestCase):
    def test_bundled_templates_load_and_validate_shape(self):
        for name in ("txt2img", "img2img"):
            workflow = workflows.load(name)
            self.assertIn("4", workflow)
            self.assertEqual(workflow["4"]["class_type"], "CheckpointLoaderSimple")

    def test_apply_overrides_dotted_path(self):
        workflow = workflows.load("txt2img")
        updated, changes = workflows.apply_overrides(
            workflow, ["5.inputs.seed=12345", "5.inputs.steps=30"]
        )
        self.assertEqual(updated["5"]["inputs"]["seed"], 12345)
        self.assertEqual(updated["5"]["inputs"]["steps"], 30)
        self.assertEqual(len(changes), 2)
        # The original is not mutated.
        self.assertEqual(workflow["5"]["inputs"]["seed"], 0)

    def test_apply_overrides_bare_input_name(self):
        workflow = workflows.load("txt2img")
        updated, changes = workflows.apply_overrides(workflow, ["seed=999"])
        self.assertEqual(updated["5"]["inputs"]["seed"], 999)
        self.assertIn("1 node", changes[0])

    def test_apply_overrides_string_value(self):
        workflow = workflows.load("txt2img")
        updated, _ = workflows.apply_overrides(workflow, ["1.inputs.text=hello world"])
        self.assertEqual(updated["1"]["inputs"]["text"], "hello world")

    def test_apply_overrides_unknown_path_fails(self):
        workflow = workflows.load("txt2img")
        with self.assertRaises(workflows.WorkflowError):
            workflows.apply_overrides(workflow, ["5.inputs.nope=1"])
        with self.assertRaises(workflows.WorkflowError):
            workflows.apply_overrides(workflow, ["noequals"])

    def test_to_ui_format_converts_api_to_graph(self):
        workflow = workflows.load("txt2img")
        ui = workflows.to_ui_format(workflow)
        self.assertEqual(ui["version"], 0.4)
        self.assertEqual(
            {node["id"] for node in ui["nodes"]},
            {int(key) for key in workflow},
        )
        # Every link reference in the API format becomes one link entry.
        link_refs = sum(
            1
            for node in workflow.values()
            for value in node.get("inputs", {}).values()
            if isinstance(value, list) and len(value) == 2 and isinstance(value[1], int)
        )
        self.assertEqual(len(ui["links"]), link_refs)
        # Order is topological: producers come before their consumers.
        order = {node["id"]: node["order"] for node in ui["nodes"]}
        for _link_id, origin_id, _slot, target_id, _type, _tslot in ui["links"]:
            self.assertLess(order[origin_id], order[target_id])
        # Widgets hold the literal (non-link) inputs, in input order.
        by_id = {node["id"]: node for node in ui["nodes"]}
        self.assertEqual(by_id[1]["widgets_values"], [workflow["1"]["inputs"]["text"]])
        self.assertEqual(by_id[8]["widgets_values"], [])

    def test_to_ui_format_rejects_bad_nodes(self):
        with self.assertRaises(workflows.WorkflowError):
            workflows.to_ui_format({"not-a-number": {"class_type": "X"}})
        with self.assertRaises(workflows.WorkflowError):
            workflows.to_ui_format({"1": {"no_class_type": True}})
        with self.assertRaises(workflows.WorkflowError):
            workflows.to_ui_format(
                {"1": {"class_type": "X", "inputs": {"link": ["9", 0]}}}
            )

    def test_find_workflow_by_path_and_name(self):
        bundled = ROOT / "workflows" / "txt2img.json"
        self.assertEqual(workflows.find("txt2img"), bundled)
        self.assertEqual(workflows.find(str(bundled)), bundled)
        with self.assertRaises(workflows.WorkflowError):
            workflows.find("definitely-not-a-workflow")


class ConfigTests(unittest.TestCase):
    def test_env_overrides_file_and_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["XDG_CONFIG_HOME"] = tmp
            os.environ["COMFY_URL"] = "http://example.com:1234/"
            try:
                self.assertEqual(config.url(), "http://example.com:1234")
                config.save({"url": "http://from-file:8188"})
                self.assertEqual(config.url(), "http://example.com:1234")
                del os.environ["COMFY_URL"]
                self.assertEqual(config.url(), "http://from-file:8188")
                self.assertEqual(config.url("http://explicit:9"), "http://explicit:9")
            finally:
                os.environ.pop("COMFY_URL", None)
                os.environ.pop("XDG_CONFIG_HOME", None)

    def test_runs_dir_defaults_env_and_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                self.assertEqual(config.runs_dir(), Path(tmp) / "unire-comfy" / "runs")
                config.save({"runs_dir": str(Path(tmp) / "from-file")})
                self.assertEqual(config.runs_dir(), Path(tmp) / "from-file")
                os.environ["COMFY_RUNS"] = tmp
                self.assertEqual(config.runs_dir(), Path(tmp))
            finally:
                os.environ.pop("XDG_CONFIG_HOME", None)
                os.environ.pop("COMFY_RUNS", None)

    def test_workflows_dir_prefers_user_then_bundled(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                self.assertTrue(config.workflows_dir().is_dir())
                os.environ["COMFY_WORKFLOWS"] = tmp
                self.assertEqual(config.workflows_dir(), Path(tmp))
            finally:
                os.environ.pop("XDG_CONFIG_HOME", None)
                os.environ.pop("COMFY_WORKFLOWS", None)


class CliTests(unittest.TestCase):
    """Drive the real bin/unire-comfy script against the mock server."""

    @classmethod
    def setUpClass(cls):
        cls.server = mock_comfy.serve(0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.tmp = tempfile.TemporaryDirectory()
        cls.env = dict(os.environ)
        cls.env.update(
            {
                "COMFY_URL": cls.base,
                "XDG_CONFIG_HOME": cls.tmp.name,
                "COMFY_WORKFLOWS": str(ROOT / "workflows"),
                "PYTHONPATH": "",
            }
        )
        cls.cli = str(ROOT / "bin" / "unire-comfy")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def run_cli(self, *args, check=True):
        proc = subprocess.run(
            [sys.executable, self.cli] + list(args),
            check=False,
            capture_output=True,
            text=True,
            env=self.env,
            timeout=30,
        )
        if check and proc.returncode != 0:
            self.fail(
                f"unire-comfy {args} failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
            )
        return proc

    def test_status_and_queue(self):
        proc = self.run_cli("status")
        self.assertIn("up", proc.stdout)
        proc = self.run_cli("status", "--json")
        self.assertEqual(
            json.loads(proc.stdout)["system"]["comfyui_version"], "0.0-mock"
        )
        self.run_cli("queue")

    def test_workflows_and_validate(self):
        proc = self.run_cli("workflows")
        self.assertIn("txt2img", proc.stdout)
        self.assertIn("img2img", proc.stdout)
        proc = self.run_cli("validate", "txt2img")
        self.assertIn("ok:", proc.stdout)

    def test_run_wait_and_history(self):
        proc = self.run_cli(
            "run", "txt2img", "--set", "5.inputs.seed=42", "--wait", "--timeout", "10"
        )
        self.assertIn("queued: prompt-", proc.stdout)
        self.assertIn("finished: success", proc.stdout)
        proc = self.run_cli("history", "-n", "3")
        self.assertIn("prompt-", proc.stdout)

    def test_run_saves_the_workflow_it_queued(self):
        proc = self.run_cli(
            "run", "txt2img", "--set", "5.inputs.seed=42", "--wait", "--timeout", "10"
        )
        self.assertIn("saved workflow:", proc.stdout)
        line = next(
            l for l in proc.stdout.splitlines() if l.startswith("saved workflow: ")
        )
        path = Path(line.split("saved workflow: ", 1)[1])
        self.assertTrue(path.is_file())
        data = json.loads(path.read_text())
        self.assertEqual(data["5"]["inputs"]["seed"], 42)

    def test_get_workflow_pulls_a_run_from_history(self):
        proc = self.run_cli("run", "txt2img", "--wait", "--timeout", "10")
        line = next(l for l in proc.stdout.splitlines() if l.startswith("queued: "))
        prompt_id = line.split("queued: ", 1)[1]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "wf.json"
            proc = self.run_cli("get-workflow", prompt_id, "--out", str(out))
            self.assertTrue(out.is_file())
            data = json.loads(out.read_text())
            self.assertEqual(data["4"]["class_type"], "CheckpointLoaderSimple")

    def test_to_ui_writes_a_loadable_graph(self):
        proc = self.run_cli("to-ui", "txt2img")
        ui = json.loads(proc.stdout)
        self.assertIn("nodes", ui)
        self.assertIn("links", ui)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "graph.json"
            self.run_cli("to-ui", "txt2img", "--out", str(out))
            self.assertTrue(out.is_file())
            self.assertEqual(json.loads(out.read_text())["version"], 0.4)

    def test_upload_then_reference_in_workflow(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
            handle.write(b"fake")
            name = handle.name
        try:
            proc = self.run_cli("upload", name)
            self.assertIn("uploaded as:", proc.stdout)
        finally:
            os.unlink(name)

    def test_config_show(self):
        proc = self.run_cli("config", "show")
        shown = json.loads(proc.stdout)
        self.assertEqual(shown["url"], self.base)
        self.assertIn("runs_dir", shown)

    def test_watch(self):
        proc = self.run_cli("watch", "--timeout", "10")
        self.assertIn("executing node 5", proc.stdout)
        self.assertIn("progress", proc.stdout)
        self.assertIn("execution finished", proc.stdout)

    def test_clear_and_interrupt(self):
        self.run_cli("clear")
        self.run_cli("interrupt")


if __name__ == "__main__":
    unittest.main()
