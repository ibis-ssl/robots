"""robotsの開発ルール、ローカルリンク、個別ログを検査する。既定はオフライン。"""
import argparse
from collections import Counter
from datetime import date
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]

# 通常の *_rules.md、基板ごとの development.md は自動で収集する。
BOARD_SECTIONS = {
    "atlas/main": "atlas-main",
    "atlas/steer": "atlasステア",
    "atlas/sub": "atlas-sub",
    "orion/main": "orion-main",
    "orion/bldc": "orion-bldc",
    "orion/sub": "orion-sub",
    "atlas/power": "atlasとorionの電源とキッカー",
    "orion/power": "atlasとorionの電源とキッカー",
}
# ファイルが存在するだけでは不足する入口。作業別に該当節まで案内する。
REQUIRED_SECTIONS = {
    "doc/firmware_update.md#fwバージョンの更新",
    "doc/hardware_rules.md#配置検討の表示ルール",
    "doc/git_rules.md#specsの取得と照合",
    "doc/git_rules.md#specsの変更",
    "specs/README.md#文書の参照方向と更新ルール",
    "specs/pc/crane_integration.md#仕様変更を取り込むとき",
}


def read(path):
    return path.read_text(encoding="utf-8-sig")


def specs_available(root):
    return (root / "specs/.git").exists() or (root / "specs/README.md").is_file()


def markdown_files(root):
    """Git管理外のビルド成果物・venv・別リポジトリのspecsは走査しない。"""
    if (root / ".git").exists():
        names = subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.md"],
            cwd=root,
        ).decode("utf-8").split("\0")
        return {root / name for name in names if name and (root / name).is_file()}
    # Git情報のない配布物や一時コピーでも実行できるようにする。
    return {p for p in root.rglob("*.md") if p.is_file() and not p.is_relative_to(root / "specs")}


def prose(text):
    """説明用のコードブロックとコメントを除く。見出しのコード表記は残す。"""
    text = re.sub(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$", "", text, flags=re.S | re.M)
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def anchors(page):
    text = prose(read(page))
    ids = set(re.findall(r"""<a\s+(?:id|name)=["']([^"']+)["']""", text))
    for title in re.findall(r"^#{1,6} +(.+)$", text, flags=re.M):
        title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", title)
        base = re.sub(r"[^\w -]", "", title.strip().lower()).replace(" ", "-")
        name, number = base, 0
        while name in ids:
            number += 1
            name = f"{base}-{number}"
        ids.add(name)
    return ids


def links(page, root, errors):
    """実在するローカルのリンク先と見出しを確認し、入口の検査にも使う。"""
    text = prose(read(page))
    # コード中のリンク例を読み飛ばす。リンクのラベル内のコード表記は保つ。
    for match in re.finditer(r"`[^`\n]*`|\[([^\]\n]*)\]\(([^)\n]+)\)", text):
        label, href = match.groups()
        if href is None:
            continue
        url = urlsplit(href)
        if url.scheme or url.netloc:
            continue
        target = (page.parent / unquote(url.path)).resolve() if url.path else page
        anchor = unquote(url.fragment)
        yield label, target, anchor
        if target.is_relative_to(root / "specs") and not specs_available(root):
            continue
        if not target.is_relative_to(root) or not target.exists():
            errors.append(f"{page.relative_to(root)} 参照先がありません {href}")
        elif anchor and target.suffix == ".md" and anchor not in anchors(target):
            errors.append(f"{page.relative_to(root)} 見出しがありません {href}")


def check_entries(root, pages, refs, errors):
    doc = root / "doc"
    rules = {
        doc / "development.md", doc / "documentation_rules.md", doc / "decisions.md",
        root / "atlas/main/doc/README.md", root / "atlas/main/doc/specs_migration.md",
        root / "atlas/steer/doc/README.md", root / "orion/main/doc/specs.md",
        doc / "work_log_rules.md", doc / "board_rules.md",
        doc / "work_log.md", doc / "work_log/archive/README.md",
    }
    for page in pages:
        parts = page.relative_to(root).parts
        if page.parent == doc and page.match("*_rules.md"):
            rules.add(page)
        if (len(parts) >= 4 and parts[0] in {"atlas", "orion"} and parts[2] == "doc"
                and page.name == "development.md" and not {"archive", "history", "records"}.intersection(parts)):
            rules.add(page)

    def require(entry, files, sections):
        if entry not in refs:
            errors.append(f"{entry.relative_to(root)} がありません")
            return
        targets = {path for _, path, _ in refs[entry]}
        headings = {f"{path.relative_to(root).as_posix()}#{key}"
                    for _, path, key in refs[entry] if key and path.is_relative_to(root)}
        missing = {p.relative_to(root).as_posix() for p in files - targets} | (sections - headings)
        for target in sorted(missing):
            errors.append(f"{entry.relative_to(root)} にリンクを追加してください {target}")

    for name in ("README.md", "AGENTS.md"):
        require(root / name, rules, REQUIRED_SECTIONS)
    for board, section in BOARD_SECTIONS.items():
        require(root / board / "README.md",
                {doc / "work_log_rules.md", doc / "work_log.md", doc / "work_log/archive/README.md"},
                {"doc/board_rules.md#全基板", f"doc/board_rules.md#{section}"})


def check_logs(root, refs, errors):
    logs = root / "doc/work_log"
    archive = logs / "archive/README.md"
    for path in logs.glob("*.md"):
        errors.append(f"{path.name} を active または archive に分類してください")
    for folder, index in (("active", root / "doc/work_log.md"), ("archive", archive)):
        if index not in refs:
            errors.append(f"{index.relative_to(root)} がありません")
            continue
        directory = logs / folder
        listed = Counter()
        contents = read(index)
        for label, path, _ in refs[index]:
            if path == archive or not path.is_relative_to(logs):
                continue
            listed[path] += 1
            if path.parent != directory:
                errors.append(f"{index.name} 分類が違います {path.name}")
            elif path.is_file() and read(path).split("\n", 1)[0] != "# " + label:
                errors.append(f"{index.name} 題名が一致しません {path.name}")
        for path in sorted(directory.rglob("*.md")):
            if path == archive:
                continue
            if listed[path] != 1:
                errors.append(f"{path.name} 一覧の登録数が {listed[path]} 件です")
            if index not in {p for _, p, _ in refs.get(path, [])}:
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
            fields = ["セットアップ", "保管理由"] if index == archive else ["セットアップ"]
            for key in fields:
                if not re.search(rf"^- {key}[ 　]+\S", text, re.M):
                    errors.append(f"{path.name} {key}を記録してください")


def check(root=ROOT):
    errors = []
    pages = markdown_files(root)
    refs = {p: list(links(p, root, errors)) for p in sorted(pages)}
    check_entries(root, pages, refs, errors)
    check_logs(root, refs, errors)
    return errors


def check_specs(root=ROOT):
    """明示指定時だけ上流を取得する。作業ツリーと採用版は切り替えない。"""
    specs = root / "specs"
    if not (specs / ".git").exists():
        return ["specs未取得。doc/git_rules.md の「specsの取得と照合」を確認してください。"]

    def git(directory, *args):
        return subprocess.check_output(["git", *args], cwd=directory, encoding="utf-8", timeout=30).strip()

    try:
        pin = git(root, "rev-parse", "HEAD:specs")
        local = git(specs, "rev-parse", "HEAD")
        staged = git(root, "rev-parse", ":specs")
        dirty = git(specs, "status", "--porcelain")
        git(specs, "fetch", "--no-tags", "origin", "refs/heads/main")
        upstream = git(specs, "rev-parse", "FETCH_HEAD")
        left, right = git(specs, "rev-list", "--left-right", "--count",
                          f"{pin}...{upstream}").split()
    except (OSError, subprocess.SubprocessError) as error:
        return [f"specsの上流比較は未確認です。取得状態と接続を確認してください。{error}"]

    print(f"specs 採用版 {pin} / 登録中 {staged} / 手元 {local} / 上流main {upstream}")
    issues = []
    if dirty or local != pin or staged != pin:
        issues.append("specsに作業中の変更または採用版との相違があります。既存の作業を確認してください。")
    if left != "0":
        issues.append("採用版が上流mainの祖先ではありません。分岐や浅い履歴を確認してください。")
    if right != "0":
        print(f"上流だけにあるコミット {right} 件。影響と採用要否を確認してください。")
    if upstream == pin:
        print("採用版と上流mainは一致しています。")
    return issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-specs", action="store_true",
                        help="specsの上流mainを取得し、採用版・登録中の版・手元と比較する")
    if parser.parse_args().check_specs:
        problems = check_specs()
        if problems:
            sys.exit("\n".join(problems))
    elif not specs_available(ROOT):
        print("specs未取得のためサブモジュール内のリンク先は検査しません。")
    issues = check()
    if issues:
        sys.exit("\n".join(issues))
    print("開発ルールの入口、Markdownのローカルリンク、作業ログの検査が完了しました。")
