"""入口・ローカルリンク・作業ログの不整合を実機とネットワークなしで再現する。"""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
from unittest.mock import patch
from tempfile import TemporaryDirectory
import unittest

from tools import check_development_docs as docs


class DocumentChecks(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def write(self, name, text):
        page = self.root / name
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(text, encoding="utf-8")
        return page

    def test_headings_and_examples(self):
        self.write("doc/a b.md", '## `コマンド` の例\n## 同名\n## 同名\n<a id="old"></a>')
        page = self.write("README.md", """[`実行例`](doc/a%20b.md#コマンド-の例)
[重複](doc/a%20b.md#同名-1) [旧リンク](doc/a%20b.md#old)
[外部](https://example.org/) <!-- [旧](missing.md) -->
`[例](no.md)`
```md
[説明](no.md)
```
~~~
[例](missing.md)
~~~
""")
        errors = []
        refs = list(docs.links(page, self.root, errors))
        self.assertEqual(errors, [])
        self.assertEqual([anchor for _, _, anchor in refs], ["コマンド-の例", "同名-1", "old"])
        self.assertEqual(refs[0][0], "`実行例`")

    def test_broken_link_and_heading(self):
        self.write("doc/page.md", "## 新しい見出し\n")
        page = self.write("README.md", "[1](missing.md) [2](../outside) [3](doc/page.md#旧名)")
        errors = []
        list(docs.links(page, self.root, errors))
        self.assertEqual(len(errors), 3)
        self.assertIn("見出しがありません", errors[-1])

    def test_specs_only_skipped_before_checkout(self):
        page = self.write("README.md", "[共通仕様](specs/README.md#更新)")
        errors = []
        self.assertEqual(len(list(docs.links(page, self.root, errors))), 1)
        self.assertFalse(errors)
        self.write("specs/.git", "gitdir: ../.git/modules/specs")
        list(docs.links(page, self.root, errors))
        self.assertIn("参照先がありません", errors.pop())
        self.write("specs/README.md", "## 以前の見出し")
        list(docs.links(page, self.root, errors))
        self.assertIn("見出しがありません", errors.pop())

    def compare_specs(self, *, local="pin", staged="pin", dirty="", upstream="pin", counts="0 0"):
        self.write("specs/.git", "gitdir: ../.git/modules/specs")
        results = ["pin", local, staged, dirty, "", upstream, counts]
        output = StringIO()
        with patch.object(subprocess, "check_output", side_effect=results) as git, redirect_stdout(output):
            errors = docs.check_specs(self.root)
        commands = [call.args[0] for call in git.call_args_list]
        self.assertIn(["git", "fetch", "--no-tags", "origin", "refs/heads/main"], commands)
        self.assertEqual(commands[-1][-1], f"pin...{upstream}")
        self.assertTrue(all(cmd[1] in {"rev-parse", "status", "fetch", "rev-list"} for cmd in commands))
        return errors, output.getvalue()

    def test_specs_updates_are_reported_without_adopting(self):
        self.assertIn("一致", self.compare_specs()[1])
        errors, output = self.compare_specs(upstream="new", counts="0 2")
        self.assertEqual(errors, [])
        self.assertIn("2 件", output)
        self.assertNotIn("一致", output)

    def test_specs_divergence_and_local_work(self):
        for case in (dict(staged="next"), dict(local="next"), dict(dirty=" M README.md"),
                     dict(upstream="fork", counts="1 2")):
            with self.subTest(case=case):
                self.assertTrue(self.compare_specs(**case)[0])

    def test_specs_checkout_or_fetch_missing(self):
        self.assertIn("未取得", docs.check_specs(self.root)[0])
        self.write("specs/.git", "gitdir: ../.git/modules/specs")
        with patch.object(subprocess, "check_output",
                          side_effect=["pin", "pin", "pin", "", subprocess.CalledProcessError(1, "fetch")]):
            self.assertIn("未確認", docs.check_specs(self.root)[0])

    def test_entries_detect_new_rules_and_wrong_sections(self):
        # 実際の入口をメモリ内だけで変更し、両方の入口への追加漏れを確認する。
        root = docs.ROOT
        pages = docs.markdown_files(root)
        entries = ["AGENTS.md", "README.md", *(f"{board}/README.md" for board in docs.BOARD_SECTIONS)]
        errors = []
        refs = {root / name: list(docs.links(root / name, root, errors)) for name in entries}
        docs.check_entries(root, pages, refs, errors)
        self.assertEqual(errors, [])
        pages.update({root / "doc/new_rules.md", root / "atlas/test/doc/guides/development.md",
                      root / "atlas/test/doc/archive/development.md"})
        for page, key in (("README.md", "fwバージョンの更新"), ("atlas/main/README.md", "atlas-main")):
            refs[root / page] = [(label, path, "" if anchor == key else anchor)
                                 for label, path, anchor in refs[root / page]]
        docs.check_entries(root, pages, refs, errors)
        self.assertEqual(sum("new_rules.md" in e for e in errors), 2)
        self.assertEqual(sum("guides/development.md" in e for e in errors), 2)
        self.assertFalse(any("archive/development.md" in e for e in errors))
        self.assertTrue(any("#fwバージョンの更新" in e for e in errors))
        self.assertTrue(any("#atlas-main" in e for e in errors))

    def log_errors(self):
        errors = []
        refs = {p: list(docs.links(p, self.root, errors)) for p in docs.markdown_files(self.root)}
        docs.check_logs(self.root, refs, errors)
        return errors

    def test_active_log_and_duplicate_registration(self):
        row = "| 2027-01-02 | [題名](work_log/active/2027-01-02-example.md) |\n"
        self.write("doc/work_log/archive/README.md", "")
        self.write("doc/work_log.md", row)
        self.write("doc/work_log/active/2027-01-02-example.md",
                   "# 題名\n- 作業日　2027-01-02\n- セットアップ　PC\n[一覧](../../work_log.md)")
        self.assertEqual(self.log_errors(), [])
        self.write("doc/work_log.md", row * 2)
        self.assertIn("登録数が 2 件", self.log_errors()[0])

    def test_archive_requires_reason_and_matching_date(self):
        self.write("doc/work_log.md", "")
        self.write("doc/work_log/archive/README.md", "| 2027-01-02 | [題名](2027-01-02-test.md) |")
        self.write("doc/work_log/archive/2027-01-02-test.md",
                   "# 題名\n- 作業日　2027-01-01\n- セットアップ　PC\n[保管一覧](README.md)")
        errors = self.log_errors()
        self.assertTrue(any("作業日" in e for e in errors))
        self.assertTrue(any("保管理由" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
