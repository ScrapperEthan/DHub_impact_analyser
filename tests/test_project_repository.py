"""Project mode against a real Git repository: the dev ref is pinned, scripts are searchable and CodeGraph coverage is checked."""

import os
import subprocess
import unittest
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from dhub.analyzer import analyze
from dhub.config import LLMConfig, Settings
from dhub.llm import ChatResult
from dhub.sources.manager import Sources
from tests.gateway_fixture import HANDOFF, ChatGateway

MANIFEST = Path(__file__).resolve().parent.parent / "demo" / "manifest.json"


class ProjectRepositoryTest(unittest.TestCase):
    @unittest.skipUnless(which("git"), "Git is required for the project repository test.")
    def test_single_dev_repository_pins_script_reads_and_covers_the_run(self):
        repo_id = "decision-engine-instant-decision-svc"
        with TemporaryDirectory() as directory:
            repo = Path(directory)

            def git(*args):
                return subprocess.check_output([
                    "git", "-C", directory, "-c", "user.name=DHub Test", "-c", "user.email=dhub@example.invalid",
                    "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={repo / 'no-hooks'}", *args,
                ], env=os.environ.copy(), text=True).strip()

            git("init", "-q", "-b", "main")
            scripts = {"run.sh": "# example_decision shell\n", "Deploy.PS1": "# example_decision powershell\n"}
            for name, text in scripts.items():
                (repo / name).write_text(text, encoding="utf-8")
            git("add", "--", *scripts)
            git("commit", "-qm", "dev script fixtures")
            dev_revision = git("rev-parse", "HEAD")
            git("branch", "dev")
            git("update-ref", "refs/remotes/origin/dev", dev_revision)
            (repo / "Deploy.PS1").write_text("# working branch\n", encoding="utf-8")
            git("commit", "-qam", "update main")

            manifest = MANIFEST
            repos = [{"repo_id": repo_id, "path": directory, "ref": "dev"}]
            codegraph = SimpleNamespace(indexed_commit=lambda _repo_id: dev_revision)
            sources = Sources(data_mode="project", manifest_path=manifest, repositories=repos, codegraph=codegraph)
            repo_snapshot, = sources.snapshot()["repositories"]
            self.assertEqual((repo_snapshot["branch"], repo_snapshot["commit_sha"]), ("dev", dev_revision))
            tracked, = Sources(
                data_mode="project", manifest_path=manifest, repositories=[{**repos[0], "ref": "origin/dev"}],
            ).snapshot()["repositories"]
            self.assertEqual((tracked["branch"], tracked["commit_sha"]), ("origin/dev", dev_revision))
            self.assertEqual(git("branch", "--show-current"), "main")
            matches = sources.search_code("example_decision", extensions=["sh", "ps1"])["results"]
            self.assertEqual({match["path"] for match in matches}, set(scripts))
            for name, text in scripts.items():
                source = sources.read_file(repo_id, name)
                self.assertEqual(source["lines"], [{"line": 1, "text": text.rstrip()}])
                self.assertEqual(source["commit_sha"], dev_revision)

            config = Settings(
                data_mode="project", manifest_path=manifest, repositories=repos,
                llm=LLMConfig(provider="openai_chat"),
            )
            response = {"report": {"requirement_summary": "Verify the scripts", "summary": "Fixture report"}}
            def chat(messages, *_args, **_kwargs):
                result = HANDOFF if "\nPhase: investigation\n" in messages[0]["content"] else response
                return ChatResult(ChatGateway._json_message(result), {})

            model = SimpleNamespace(chat=chat)
            with patch("dhub.agents.runtime.create_client", return_value=model):
                with patch("dhub.analyzer.load_codegraph", return_value=codegraph):
                    status, report, detail = analyze(config, "Verify the scripts", lambda _: None, lambda _: None)
                    self.assertEqual((status, report["open_questions"], detail), ("succeeded", [], None))
                status, report, _ = analyze(config, "Verify the scripts", lambda _: None, lambda _: None)
                self.assertEqual(status, "partial")
                self.assertTrue(any("CodeGraph index" in gap for gap in report["open_questions"]))

if __name__ == "__main__":
    unittest.main()
