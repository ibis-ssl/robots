"""モーター/AB未接続のV4をRTTで読出し検証し、JSONLと判定を保存する。書込・リセット・CAN送信なし。"""
import argparse
import contextlib
import datetime
import json
import math
from pathlib import Path
import time
from dual_v4 import Client, decoded_snapshot


def evaluate(info, snapshots, duration):
    errors = []
    if info['hclk'] != 168000000 or info['control_hz'] != 2000:
        errors.append('CPU/制御クロックが期待値と不一致')
    if len(snapshots) < 2:
        return errors + ['サンプル不足']
    for s in snapshots:
        if s['can_active']: errors.append('CANが監視専用ではない')
        if s['error']: errors.append(f'FW fault {s["error"]}, axis {s["fault_axis"]}')
        if s['isr_max_us'] > 125 or s['overruns']: errors.append('ISR目標125 usを超過')
        if not 0 <= s['battery'] <= 36.3: errors.append('電圧ADCが無効/範囲外')
        for i, a in enumerate(s['axis']):
            if a['count'] != 0: errors.append(f'M{i}: AB未接続でcountが変化')
            if a['duty'] != 0 or a['reference']: errors.append(f'M{i}: 停止/基準無効の条件不成立')
            if a['sensor_age'] >= 2: errors.append(f'M{i}: SPI取得の鮮度が2 ms以上')
    for i in range(2):
        if snapshots[-1]['axis'][i]['spi_errors'] != snapshots[0]['axis'][i]['spi_errors']:
            errors.append(f'M{i}: SPIエラーが増加')
    ticks = (snapshots[-1]['tick'] - snapshots[0]['tick']) & 0xffffffff
    hz = ticks / duration
    if not 1960 <= hz <= 2040:
        errors.append(f'制御周期の実測が範囲外: {hz:.1f} Hz')
    return sorted(set(errors))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', default='127.0.0.1'); p.add_argument('--port', type=int, default=19021)
    p.add_argument('--seconds', type=float, default=10)
    p.add_argument('--output', type=Path)
    a = p.parse_args()
    if not math.isfinite(a.seconds) or a.seconds < 2: p.error('--seconds は2以上')
    directory = a.output or Path(__file__).resolve().parents[1]/'log'/'dual_v4'/datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    directory.mkdir(parents=True, exist_ok=False)
    snapshots = []
    with contextlib.closing(Client(a.host, a.port)) as c, (directory/'samples.jsonl').open('w', encoding='utf8') as out:
        (directory/'info.json').write_text(json.dumps(c.info, indent=2), encoding='utf8')
        first = last = None
        deadline = time.monotonic() + a.seconds
        while time.monotonic() < deadline:
            s = decoded_snapshot(c.request(1)); at = time.monotonic()
            if first is None: first = at
            last = at
            s['host_monotonic'] = at; snapshots.append(s)
            out.write(json.dumps(s, ensure_ascii=False)+'\n'); out.flush()
            time.sleep(0.05)
        errors = evaluate(c.info, snapshots, max(0.001, last-first))
    result = dict(passed=not errors, errors=errors, samples=len(snapshots),
                  note='SPI転送成立だけではMA732接続/磁石を証明しません。各軸を手回しし、対応軸rawの変化を別途確認してください')
    (directory/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps(result, ensure_ascii=False, indent=2)); print(directory)
    if errors: raise SystemExit(1)


if __name__ == '__main__':
    main()
