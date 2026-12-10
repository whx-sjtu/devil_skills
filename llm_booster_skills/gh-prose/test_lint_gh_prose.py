import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from lint_gh_prose import BUDGET, lint


SCRIPT = Path(__file__).with_name("lint_gh_prose.py")


class LintTests(unittest.TestCase):
    def test_two_argument_api_stays_english(self):
        self.assertEqual(lint("Ready. No blocking issues.", "comment"), [])
        self.assertIn("line 1: non-English text: '中'", lint("Ready. 中文。", "comment"))
        self.assertTrue(any("state or ask" in hit for hit in lint("已更新。", "comment")))

    def test_english_budget_boundaries_are_unchanged(self):
        for kind, budget in BUDGET.items():
            with self.subTest(kind=kind):
                at_limit = "Ready " + "word " * (budget - 1)
                self.assertFalse(any("budget" in hit for hit in lint(at_limit, kind)))
                self.assertIn(
                    f"{budget + 1} words outside <details>/code, budget {budget}",
                    lint(at_limit + "word", kind),
                )

    def test_chinese_comment_requires_a_first_line_starter(self):
        for text in ("正文已更新。", "正文如下。\n待评审。", "这是一段普通说明。", ""):
            with self.subTest(text=text):
                self.assertTrue(any("state or ask" in hit for hit in lint(text, "comment", "中文")))
        self.assertEqual(lint("\n**待评审**。", "comment", "中文"), [])

    def test_form_checks_still_apply_in_both_languages(self):
        for language, state in (("English", "Ready."), ("中文", "已更新。")):
            for text, expected in (
                ("**a** **b** **c** **d**", "bold spans"),
                ("—", "em dash"),
                ("😀", "emoji"),
                ("D12", "private ref"),
                ("module.py:12", "line number"),
                ("docker cp", "process narration"),
                ("\n".join("- item" for _ in range(7)), "list/table"),
            ):
                with self.subTest(language=language, expected=expected):
                    hits = lint(state + "\n" + text, "comment", language)
                    self.assertTrue(any(expected in hit for hit in hits), hits)

    def test_existing_list_slack_is_preserved(self):
        for language in ("English", "中文"):
            text = "Ready.\n" + "\n".join("- item" for _ in range(6))
            self.assertEqual(lint(text, "comment", language), [])

    def test_chinese_mode_does_not_allow_kana_or_hangul(self):
        for text in ("待评审。かな", "待评审。한글"):
            with self.subTest(text=text):
                self.assertTrue(any("non-English text" in hit for hit in lint(text, "comment", "中文")))

    def test_review_still_requires_verdict_and_sha(self):
        for language in ("English", "中文"):
            for verdict in ("APPROVE", "REQUEST CHANGES"):
                self.assertEqual(lint(f"{verdict} @ abc1234.", "review", language), [])
                hits = lint(verdict, "review", language)
                self.assertTrue(any("verdict naming its head sha" in hit for hit in hits))
        hits = lint("待评审。", "review", "中文")
        self.assertTrue(any("verdict naming its head sha" in hit for hit in hits))

    def test_existing_kind_exceptions_are_preserved(self):
        for language in ("English", "中文"):
            self.assertEqual(lint("Round 2 pushed abc1234.", "comment", language), [])
            self.assertTrue(any("round history" in hit for hit in lint("Round 2 pushed abc1234.", "pr", language)))
            self.assertEqual(lint("module.py:12", "inline", language), [])
            self.assertEqual(lint("Symptom.", "issue", language), [])
            self.assertEqual(lint("Task.", "brief", language), [])

    def test_hidden_evidence_and_code_still_excluded(self):
        evidence = "字 " * 400 + "— 😀 D12 **a** **b** **c** **d**"
        for language in ("English", "中文"):
            for hidden in (f"<details>{evidence}</details>", f"```\n{evidence}\n```"):
                with self.subTest(language=language, hidden=hidden[:12]):
                    self.assertEqual(lint("Ready.\n" + hidden, "comment", language), [])

    def test_chinese_budgets_count_unspaced_characters_and_latin_words(self):
        for kind, budget in BUDGET.items():
            for prefix, size in (("无阻塞", 3), ("Ready ", 1)):
                with self.subTest(kind=kind, prefix=prefix):
                    at_limit = prefix + "字" * (budget - size)
                    self.assertFalse(any("budget" in hit for hit in lint(at_limit, kind, "中文")))
                    self.assertTrue(any("budget" in hit for hit in lint(at_limit + "字", kind, "中文")))

    def test_unknown_api_language_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "French"):
            lint("Ready.", "comment", language="French")

    def test_chinese_state_and_ask_starters(self):
        for text in ("待评审。", "已更新正文。", "无阻塞。", "需要确认：是否发布？"):
            with self.subTest(text=text):
                self.assertEqual(lint(text, "comment", language="中文"), [])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cwd = self.root / "project" / "nested"
        self.cwd.mkdir(parents=True)
        self.body = self.root / "body.md"

    def overlay(self, directory, text):
        path = directory / ".claude" / "agent-team.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run_cli(self, text, *args):
        self.body.write_text(text, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--kind", "comment", *args, str(self.body)],
            cwd=self.cwd, capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )

    def test_explicit_language_overrides_project(self):
        for configured, explicit, text, code in (
            ("English", "中文", "已更新正文。", 0),
            ("中文", "English", "Ready. 中文。", 1),
            ("中文", "English", "Ready. No blocking issues.", 0),
        ):
            with self.subTest(configured=configured, explicit=explicit, text=text):
                self.overlay(self.cwd.parent, f"---\npublish_language: {configured}\n---\n")
                result = self.run_cli(text, "--language", explicit)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                if code:
                    self.assertIn("non-English text", result.stdout)

    def test_unknown_overlay_language_is_not_silently_accepted(self):
        for value in ("French", "", "english"):
            with self.subTest(value=value):
                self.overlay(self.cwd.parent, f"---\npublish_language: {value}\n---\n")
                result = self.run_cli("Ready.")
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("publish_language", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_invalid_overlay_frontmatter_is_rejected(self):
        for text in (
            "publish_language: 中文\n",
            "---\npublish_language: 中文\n",
            "---\npublish_language 中文\n---\n",
            "---\npublish_language: English\npublish_language: 中文\n---\n",
        ):
            with self.subTest(text=text):
                self.overlay(self.cwd.parent, text)
                result = self.run_cli("Ready.")
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_overlay_requires_nonempty_top_level_flat_entries(self):
        for entry in (
            "settings:\n  publish_language: 中文",
            "  publish_language: 中文",
            "\trepo: example/project",
            ": broken",
            "repo:",
            "repo:   ",
        ):
            with self.subTest(entry=entry):
                self.overlay(self.cwd.parent, f"---\n{entry}\n---\n")
                result = self.run_cli("Ready.")
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("key: value", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_cli_honors_chinese_project_overlay(self):
        self.overlay(self.cwd.parent, "---\npublish_language: 中文\n---\n")
        result = self.run_cli("待评审。无阻塞。")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "clean")

    def test_nearest_overlay_wins_over_parent(self):
        self.overlay(self.root, "---\npublish_language: 中文\n---\n")
        self.overlay(self.cwd.parent, "---\npublish_language: English\n---\n")
        result = self.run_cli("Ready. 中文。")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("non-English text", result.stdout)

    def test_missing_language_defaults_to_english_without_reading_body_or_parent(self):
        self.overlay(self.root, "---\npublish_language: 中文\n---\n")
        self.overlay(self.cwd.parent, "---\n# publish_language: 中文\nrepo: example/project\n---\npublish_language: 中文\n")
        result = self.run_cli("Ready. 中文。")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("non-English text", result.stdout)

    def test_no_overlay_defaults_to_english(self):
        result = self.run_cli("Ready. No blocking issues.")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.run_cli("Ready. 中文。")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("non-English text", result.stdout)

    def test_unknown_explicit_language_is_rejected(self):
        result = self.run_cli("Ready.", "--language", "French")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("invalid choice", result.stderr)

    def test_explicit_language_bypasses_invalid_overlay(self):
        for entry in (
            "publish_language: French",
            "settings:\n  publish_language: 中文",
            "  publish_language: 中文",
            ": broken",
            "repo:",
        ):
            for language, text in (("中文", "已更新。"), ("English", "Ready.")):
                with self.subTest(entry=entry, language=language):
                    self.overlay(self.cwd.parent, f"---\n{entry}\n---\n")
                    result = self.run_cli(text, "--language", language)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_chinese_cli_still_rejects_bad_form(self):
        self.overlay(self.cwd.parent, "---\npublish_language: 中文\n---\n")
        result = self.run_cli("已更新。— 😀")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("em dash", result.stdout)
        self.assertIn("emoji", result.stdout)


if __name__ == "__main__":
    unittest.main()
