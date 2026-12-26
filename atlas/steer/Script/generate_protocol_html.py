"""現行CAN/限定RTTのMarkdown正本から、外部依存のないオフラインHTMLを生成する。"""
from html import escape
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def inline(text):
    text = escape(text)
    text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)
    return re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', text)


def render(text):
    output = []; table = False; listing = False
    for line in text.splitlines():
        if line.startswith('|'):
            if re.match(r'^\|[\s:|-]+\|$', line):
                continue
            first = not table
            if first:
                output.append('<table>'); table = True
            cell = 'th' if first else 'td'
            output.append('<tr>'+''.join(f'<{cell}>{inline(v.strip())}</{cell}>' for v in line.strip('|').split('|'))+'</tr>')
            continue
        if table:
            output.append('</table>'); table = False
        if line.startswith('- '):
            if not listing:
                output.append('<ul>'); listing = True
            output.append('<li>'+inline(line[2:])+'</li>'); continue
        if listing:
            output.append('</ul>'); listing = False
        if not line.strip():
            continue
        heading = re.match(r'^(#{1,3}) (.*)', line)
        if heading:
            level = len(heading[1])+1
            output.append(f'<h{level}>{inline(heading[2])}</h{level}>')
        else:
            output.append('<p>'+inline(line)+'</p>')
    if table:output.append('</table>')
    if listing:output.append('</ul>')
    return '\n'.join(output)


def generate():
    sections = []
    for identifier, source in [('can','can_protocol.md'),('rpc','dual_v4_debug_rpc.md')]:
        sections.append(f'<section id="{identifier}">'+render((ROOT/'doc'/source).read_text(encoding='utf-8'))+'</section>')
    return '''<!doctype html>
<html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>V4 CAN / 限定RTT プロトコル</title>
<style>body{font:15px/1.65 system-ui,sans-serif;color:#243247;background:#f1f4f8;margin:0}main{max-width:1150px;margin:auto;padding:24px}section{background:white;padding:24px;margin:20px 0;border-radius:10px}table{border-collapse:collapse;width:100%;margin:18px 0;font-size:14px}th,td{border:1px solid #d4dce7;padding:8px;text-align:left;vertical-align:top}th{background:#e9eff7}code{background:#edf1f5;padding:2px 4px;overflow-wrap:anywhere}a{color:#1e5fbd}h2,h3{line-height:1.4}@media(max-width:700px){main{padding:8px}section{padding:12px;overflow-x:auto}}</style>
<main><h1>V4 通信プロトコル</h1><p>同一CANバス上の2基板・4軸のDuty動作を実機確認済み。CAN/限定RTTのMarkdownから生成。</p>
<nav><a href="#can">CAN</a> / <a href="#rpc">RTT・CAN保守</a> / <a href="fw_spec.md">FW仕様</a></nav>
'''+ '\n'.join(sections)+'</main></html>\n'


if __name__ == '__main__':
    (ROOT/'doc/communication_protocol.html').write_text(generate(),encoding='utf-8')
