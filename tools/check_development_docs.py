"""開発ルールへのリンクと作業ログの一覧・記録項目をローカルとCIで検査する。"""
from collections import Counter
from datetime import date
from pathlib import Path
import re
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "doc"
LOGS = DOC / "work_log"
ACTIVE = DOC / "work_log.md"
ARCHIVE = LOGS / "archive/README.md"


def read(path):
    return path.read_text(encoding="utf-8-sig")


def links(page, errors):
    """コード例と外部URLを除き、リポジトリ内を指すMarkdownリンクを調べる。"""
    text = re.sub(r"^```.*?^```[^\n]*", "", read(page), flags=re.S | re.M)
    text = re.sub(r"`[^`\n]*`", "", text)
    for label, href in re.findall(r"\[([^\]\n]*)\]\(([^)\n]+)\)", text):
        if re.match(r"\w+:", href):
            continue
        name, _, anchor = unquote(href).partition("#")
        target = (page.parent / name).resolve() if name else page
        yield label, target
        if target.is_relative_to(ROOT / "specs") and not (ROOT / "specs/.git").exists() and not (ROOT / "specs/README.md").exists():
            continue
        if not target.is_relative_to(ROOT) or not target.exists():
            errors.append(f"{page.relative_to(ROOT)} 参照先がありません {href}")
        elif anchor and target.suffix == ".md":
            titles = re.findall(r"^#+ (.+)$", read(target), flags=re.M)
            ids = {re.sub(r"[^\w -]", "", t.lower()).replace(" ", "-") for t in titles}
            if anchor not in ids:
                errors.append(f"{page.relative_to(ROOT)} 見出しがありません {href}")


def check():
    errors = []
    rules = {DOC / "development.md", DOC / "work_log_rules.md", *DOC.glob("*_rules.md")}
    rules.update({
        ROOT / "atlas/main/doc/README.md",
        ROOT / "atlas/main/doc/specs_migration.md",
        ROOT / "atlas/steer/doc/README.md",
        ROOT / "orion/main/doc/specs.md",
    })
    for board in ("atlas/main", "atlas/steer", "atlas/sub", "atlas/power",
                  "orion/main", "orion/bldc", "orion/sub", "orion/power"):
        page = ROOT / board / "README.md"
        targets = {path for _, path in links(page, errors)}
        for missing in {DOC / "board_rules.md", DOC / "work_log_rules.md", ACTIVE, ARCHIVE} - targets:
            errors.append(f"{board}/README.md にリンクを追加してください {missing.relative_to(ROOT)}")
    for machine in ("atlas", "orion"):
        for page in (ROOT / machine).glob("*/doc/**/development.md"):
            if not {"archive", "history", "records"}.intersection(page.relative_to(ROOT).parts):
                rules.add(page)
    required = rules | {ACTIVE, ARCHIVE, ROOT / "specs/README.md", ROOT / "specs/pc/crane_integration.md"}
    for entry in (ROOT / "README.md", ROOT / "AGENTS.md"):
        targets = {path for _, path in links(entry, errors)}
        for missing in sorted(required - targets):
            errors.append(f"{entry.name} にリンクを追加してください {missing.relative_to(ROOT)}")
    # 個別ログの移動時に基板側に残ったリンクも検出する。
    sources = set()
    for machine in ("atlas", "orion"):
        for page in (ROOT / machine).glob("*/doc/**/*.md"):
            if "/work_log/" in read(page):
                sources.add(page)
    for page in sorted(rules | sources | {DOC / "overview.md"}):
        list(links(page, errors))

    for path in LOGS.glob("*.md"):
        errors.append(f"{path.name} を active または archive に分類してください")
    for folder, index in (("active", ACTIVE), ("archive", ARCHIVE)):
        directory = LOGS / folder
        listed = Counter()
        contents = read(index)
        for label, path in links(index, errors):
            if path == ARCHIVE or not path.is_relative_to(LOGS):
                continue
            listed[path] += 1
            if path.parent != directory:
                errors.append(f"{index.name} 分類が違います {path.name}")
            elif path.is_file() and read(path).split("\n", 1)[0] != "# " + label:
                errors.append(f"{index.name} 題名が一致しません {path.name}")
        for path in sorted(directory.rglob("*.md")):
            if path == ARCHIVE:
                continue
            if listed[path] != 1:
                errors.append(f"{path.name} 一覧の登録数が {listed[path]} 件です")
            if index not in {p for _, p in links(path, errors)}:
                errors.append(f"{path.name} 一覧へのリンクがありません")
            text = read(path)
            day = path.name[:10]
            try:
                date.fromisoformat(day)
            except ValueError:
                errors.append(f"{path.name} ファイル名の日付が不正です")
            relative = path.relative_to(index.parent).as_posix()
            if not re.search(rf"^\| {day} \| .*\]\({re.escape(relative)}\)", contents, re.M):
                errors.append(f"{path.name} 一覧の日付またはリンクが一致しません")
            if not re.search(rf"^- 作業日[ 　]+{day}(?!\d)", text, re.M):
                errors.append(f"{path.name} 作業日を確認してください")
            fields = ["セットアップ", "保管理由"] if index == ARCHIVE else ["セットアップ"]
            for key in fields:
                if not re.search(rf"^- {key}[ 　]+\S", text, re.M):
                    errors.append(f"{path.name} {key}を記録してください")
    return errors


if __name__ == "__main__":
    if not (ROOT / "specs/README.md").exists():
        print("specs未取得のためサブモジュール内のリンク先は検査しません。")
    issues = check()
    if issues:
        sys.exit("\n".join(issues))
    print("開発ルールへのリンクと作業ログの検査が完了しました。")
