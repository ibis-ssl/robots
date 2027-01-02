"""Check current V4 document links and shared protocol identifiers/limits without hardware or network access."""
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

ROOT=Path(__file__).resolve().parent.parent
REPO=ROOT.parents[1]


class HtmlLinks(HTMLParser):
    def __init__(self):super().__init__();self.targets=[]
    def handle_starttag(self,tag,attrs):
        self.targets.extend(value for key,value in attrs if key in ('href','src') and value)


def check_links():
    errors=[];checked=0;artifacts=0
    files=list((ROOT/'doc').rglob('*.md'))+list((ROOT/'doc').rglob('*.html'))
    files += [ROOT/p for p in ('README.md','Tool/README.md','Tool/dual_debug/README.md','Script/README.md')]
    for source in files:
        if 'archive' in source.relative_to(ROOT).parts:continue
        text=source.read_text(encoding='utf-8')
        if source.suffix=='.md':
            text=re.sub(r'(?ms)^```[^\n]*\n.*?^```[^\n]*','',text)
            targets=re.findall(r'!?\[[^\]\n]*\]\(([^\s)]+)(?:\s+[^)\n]*)?\)',text)
            targets+=re.findall(r'(?m)^\[[^\]]+\]:\s*(\S+)',text)
        else:
            parser=HtmlLinks();parser.feed(text);targets=parser.targets
        for target in targets:
            target=target.strip('<>')
            parsed=urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path or parsed.path.startswith('/'):continue
            destination=(source.parent/unquote(parsed.path)).resolve()
            try:relative=destination.relative_to(REPO).as_posix()
            except ValueError:errors.append(f'{source.relative_to(ROOT)}: outside repository: {target}');continue
            if relative.startswith('specs/') and not (REPO/'specs/README.md').exists():continue
            if destination.is_relative_to(ROOT) and destination.relative_to(ROOT).as_posix().startswith(('build/','Script/log/','Tool/log/','log/')):
                artifacts+=1;continue
            if not destination.exists():errors.append(f'{source.relative_to(ROOT)}: missing: {target}')
            else:checked+=1
    return errors,checked,artifacts


def check_protocol():
    from generate_protocol_html import generate
    errors=[]
    can=(ROOT/'doc/can_protocol.md').read_text(encoding='utf-8')
    rpc=(ROOT/'doc/dual_v4_debug_rpc.md').read_text(encoding='utf-8')
    html=(ROOT/'doc/communication_protocol.html').read_text(encoding='utf-8')
    if html!=generate():errors.append('protocol: HTML differs from current Markdown; run Script/generate_protocol_html.py')
    for identifier in ('0x000','0x120','0x122','0x130','0x132','0x230','0x232','0x290','0x292','0x350','0x352','0x510','0x512'):
        if identifier not in can:errors.append(f'protocol: CAN ID missing: {identifier}')
    settings=(ROOT/'Core/Dual/dual_settings.h').read_text(encoding='utf-8')
    version=int(re.search(r'#define DUAL_SETTINGS_VERSION (\d+)U',settings).group(1))
    size=int(re.search(r'sizeof\(dual_settings_t\) == (\d+)',settings).group(1))
    if f'設定形式V{version}' not in rpc or f'{size} byte' not in rpc:errors.append('protocol: settings layout differs from firmware')
    return errors


def check_homing_limits(root=ROOT):
    """標準の初期校正について、FWの値と仕様表・PC用定数の単位をそろえて比べる。"""
    def number(path, pattern):
        matches = re.findall(pattern, (root / path).read_text(encoding="utf-8"), flags=re.M)
        if len(matches) != 1:
            raise ValueError(f"{path} で値を一つに特定できません {pattern}")
        return float(matches[0])

    firmware = "Core/Dual/dual_atlas.c"
    control = "Core/Dual/dual_debug_control.c"
    pc = "Tool/dual_debug/atlas_protocol.py"
    spec = "doc/fw_spec.md"
    current = number(firmware, r"\bATLAS_INIT_CURRENT_MA\s*=\s*(\d+)[uU]?\s*[,}]") / 1000
    duty = number(firmware, r"\bATLAS_INIT_DUTY_PERMILLE\s*=\s*(\d+)[uU]?\s*[,}]") / 10
    cutoff = number(control, r"in->current\s*>\s*([\d.]+)f\s*\)\s*return\s+OVERCURRENT\b")
    errors = []
    for label, unit, expected in (("探索・中立のDuty", "%", duty),
                                  ("駆動時の電流指定", "A", current), ("過電流停止", "A超", cutoff)):
        actual = number(spec, rf"^\| *{label} *\| *([\d.]+) *{unit} *\|")
        if actual != expected:
            errors.append(f"{spec} {label}は{actual:g}{unit}、FWは{expected:g}{unit}")
    for key, expected in (("INIT_CURRENT_LIMIT_A", current), ("INIT_DUTY_LIMIT_PERCENT", duty)):
        actual = number(pc, rf"^{key}\s*=\s*([\d.]+)\s*$")
        if actual != expected:
            errors.append(f"{pc} {key}は{actual:g}、FWは{expected:g}")
    return errors


def main():
    errors,checked,artifacts=check_links()
    try:errors+=check_protocol()
    except (AttributeError,ValueError) as error:errors.append(f'protocol: could not parse contract: {error}')
    try:
        errors += check_homing_limits()
    except (OSError, ValueError) as error:
        errors.append(f"初期校正の定義を確認してください {error}")
    for error in errors:print(error)
    print(f'Document links: {checked}; local log/artifact references excluded: {artifacts}; errors: {len(errors)}')
    return int(bool(errors))


if __name__=='__main__':sys.exit(main())
