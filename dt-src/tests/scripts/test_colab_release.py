"""Offline lifecycle checks. No real Colab CLI is called by these tests."""

from argparse import Namespace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "colab_gpu"))
import runner
if sys.platform == "linux":
    import job
sys.path.pop(0)


class ReleaseTest(unittest.TestCase):
    def test_stop_verifies_remote_endpoint_and_leaves_other_sessions_alone(self):
        old = {"existing-endpoint": "unrelated"}
        with (patch.object(runner, "cli", return_value="Session terminated.") as stop,
              patch.object(runner, "assignments",
                           side_effect=[dict(old, pending="ours"), old]),
              patch.object(runner.time, "sleep")):
            self.assertEqual(runner.release("ours", old, "pending", True), "STOPPED")
        self.assertEqual(stop.call_count, 2)
        for call in stop.call_args_list:
            self.assertEqual(call.args, ("stop", "-s", "ours"))

    def test_rejected_allocation_is_not_a_stopped_gpu(self):
        old = {"existing-endpoint": "unrelated"}
        with (patch.object(runner, "cli", return_value="Session 'ours' not found."),
              patch.object(runner, "assignments", return_value=old)):
            self.assertEqual(runner.release("ours", old, None, False), "NO_NEW_ASSIGNMENT")

    def test_unknown_new_assignment_never_counts_as_confirmed_release(self):
        with (patch.object(runner, "cli", return_value="Session 'ours' not found."),
              patch.object(runner, "assignments", return_value={"unknown-endpoint": "?"}),
              patch.object(runner.time, "sleep")):
            with self.assertRaisesRegex(RuntimeError, "release unverified"):
                runner.release("ours", {}, None, False)

    @unittest.skipUnless(sys.platform == "linux", "the Colab runner uses a WSL file lock")
    def test_unscored_recovery_preserves_dispatch_and_cannot_replay_completed_rows(self):
        with tempfile.TemporaryDirectory() as scratch:
            slot = Path(scratch)
            prior = slot / "lucern-b1-abc"
            prior.mkdir()
            marker = slot / "worker-dispatched"
            marker.write_text(prior.name)
            (prior / "runtime.json").write_text(json.dumps(
                {"session": prior.name, "status": "FAILED", "release": "STOPPED"}))
            finish = {"diagnostics": ["ModuleNotFoundError: missing dependency"],
                      "stage": {"stage": "predicting", "dataset": "v1", "completed": 1}}
            (prior / "finish.json").write_text(json.dumps(finish))
            with self.assertRaises(ValueError):
                job.recover_unscored_b1(slot, marker, "b1", "main1")
            finish["stage"] = {"stage": "indexing", "dataset": "v1"}
            (prior / "finish.json").write_text(json.dumps(finish))
            with self.assertRaises(ValueError):
                job.recover_unscored_b1(slot, marker, "b1", "blind")
            job.recover_unscored_b1(slot, marker, "b1", "main1")
            self.assertEqual((prior / "worker-dispatched").read_text(), prior.name)
            self.assertFalse(marker.exists())

    @unittest.skipUnless(sys.platform == "linux", "the Colab runner uses a WSL file lock")
    def test_failed_preflight_releases_before_sending_corpus_or_consuming_round(self):
        with tempfile.TemporaryDirectory() as scratch:
            tmp = Path(scratch)
            archive = tmp / "input.zip"
            with ZipFile(archive, "w") as bundle:
                bundle.writestr("worker.py", "")
                bundle.writestr("sources/doc.py", "local sample, never executed")
            req = tmp / "requirements.txt"
            req.touch()
            args = Namespace(task="b1", round="main1", entry="worker.py", gpu="l4",
                             ledger=tmp / "runs", archive=archive, requirements=req,
                             high_mem=False, revisions={}, preflight=True, worker_arg=[], resume_unscored=False)

            def fake_cli(command, *argv, **kwargs):
                if command == "new":
                    self.assertEqual(kwargs["env"]["COLAB_CLI_ASSIGN_RETRIES"], "2")
                if command == "upload" and argv[-1].endswith("bootstrap.zip"):
                    with ZipFile(argv[-2]) as bootstrap:
                        self.assertEqual(bootstrap.namelist(), ["worker.py"])
                if command == "download":
                    Path(argv[-1]).write_text('{"ready": false}')
                return ""

            with (patch.object(job.uuid, "uuid4") as uid,
                  patch.object(job, "assignments", side_effect=[{}, {"allocated": "lucern-b1-abc"}]),
                  patch.object(job, "cli", side_effect=fake_cli),
                  patch.object(job, "release", return_value="STOPPED") as release,
                  patch.object(job, "upload_inputs") as transfer,
                  patch("builtins.print")):
                uid.return_value.hex = "abc"
                self.assertEqual(job.run(args), 1)
            transfer.assert_not_called()
            release.assert_called_once_with("lucern-b1-abc", {}, "allocated", True)
            self.assertFalse((args.ledger / "main1/b1/worker-dispatched").exists())
            record = json.loads(next(args.ledger.rglob("runtime.json")).read_text())
            self.assertEqual((record["status"], record["release"]), ("FAILED", "STOPPED"))


if __name__ == "__main__":
    unittest.main()
