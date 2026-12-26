"""V4 USART3/ST-Link VCPを受信専用で保存する。MCUへの送信・リセット・駆動は行わない。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import serial
from serial.tools import list_ports


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',help='ST-Link VCP (for example COM167); auto-detect if omitted')
    parser.add_argument('--seconds',type=float,default=60,help='0: until Ctrl+C')
    parser.add_argument('--output',type=Path,help='raw UART file; timestamped JSONL is saved alongside')
    args=parser.parse_args(argv)
    if not 0<=args.seconds<=86400:parser.error('--seconds must be 0..86400')
    if not args.port:
        ports=[p.device for p in list_ports.comports() if p.vid==0x0483 and p.pid in (0x374b,0x374e,0x374f,0x3754)]
        if len(ports)!=1:parser.error('Specify --port: exactly one ST-Link VCP was not found')
        args.port=ports[0]
    target=args.output or Path(__file__).resolve().parent/'log/uart'/datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_UTC.log')
    target.parent.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();buffer=b'';count=0;faults=0;last_flush=started
    # Exclusive file creation protects previous evidence from accidental overwrite.
    with serial.Serial(args.port,2000000,timeout=.1) as uart,target.open('xb') as raw,target.with_suffix('.jsonl').open('x',encoding='utf-8') as records:
        print(f'Receiving {args.port}, 2000000 baud, 8N1 -> {target}',flush=True)
        try:
            while args.seconds==0 or time.monotonic()-started<args.seconds:
                data=uart.read(4096)
                if data:
                    raw.write(data);buffer+=data
                    while b'\n' in buffer:
                        line,buffer=buffer.split(b'\n',1);decoded=line.decode('ascii',errors='replace').rstrip('\r')
                        records.write(json.dumps({'utc':datetime.now(timezone.utc).isoformat(),'t_us':round((time.monotonic()-started)*1e6),'line':decoded})+'\n');count+=1
                        if decoded.startswith('FAULT'):print(decoded,flush=True);faults+=1
                    if len(buffer)>65536:
                        records.write(json.dumps({'warning':'unterminated UART data','bytes':len(buffer)})+'\n');buffer=b''
                if time.monotonic()-last_flush>=1:raw.flush();records.flush();last_flush=time.monotonic()
        except KeyboardInterrupt:pass
    print(json.dumps({'raw':str(target),'lines':count,'fault_lines':faults,'seconds':round(time.monotonic()-started,3)}));return 0


if __name__=='__main__':raise SystemExit(main())
