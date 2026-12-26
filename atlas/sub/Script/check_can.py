"""Atlas standalone CAN check: only neutral commands are sent. Requires pyserial."""
import argparse, collections, pathlib, re, struct, time, serial
p=argparse.ArgumentParser()
p.add_argument('--can',required=True,help='WeAct USB2CANV1 SLCAN serial port')
p.add_argument('--uart',required=True,help='Atlas ST-Link VCP')
p.add_argument('--neutral',action='store_true',help='send only 0x104 duty zero on an isolated bench')
args=p.parse_args()
out=pathlib.Path('doc/logs')/time.strftime('CAN-%Y%m%d-%H%M%S')
out.mkdir(parents=True,exist_ok=True)
raw=bytearray()
dbg=bytearray()
commands=[]
with serial.Serial(args.can,1000000,timeout=.05,write_timeout=.2) as bus, serial.Serial(args.uart,2000000,timeout=.02) as uart:
    try:
        for cmd in (b'C',b'V',b'S8',b'O'):
            bus.write(cmd+b'\r')
            reply=bus.read_until(b'\r')
            if cmd==b'V':
                if b'WeAct' not in reply: raise RuntimeError(reply)
                print(reply.strip())
            elif reply!=b'\r':raise RuntimeError((cmd,reply))
        t0=time.monotonic()
        while True:
            t=time.monotonic()-t0
            if t>=3:break
            raw.extend(bus.read(bus.in_waiting))
            dbg.extend(uart.read(uart.in_waiting))
            if args.neutral and len(commands)<20 and t>=1+len(commands)*.05:
                if not commands:
                    ids=set(re.findall(rb'(?:^|\r)t([0-9A-Fa-f]{3})',raw))
                    if ids!={b'204',b'214',b'240'} or b'cmd=1' in dbg or re.search(rb'(?:^|\r)[TdDrR]',raw):
                        raise RuntimeError('unexpected bus activity or missing Atlas IDs')
                bus.write(b't10480000000000000000\r')
                commands.append(t)
            time.sleep(.001)
    finally:
        bus.write(b'C\r')
        (out/'bus.slcan').write_bytes(raw)
        (out/'uart.txt').write_bytes(dbg)
        (out/'sent.txt').write_text(''.join(f'{t:.6f} 104 0000000000000000\n' for t in commands))
frames=collections.defaultdict(list)
for mid,data in re.findall(rb'(?:^|\r)t([0-9a-fA-F]{3})8([0-9a-fA-F]{16})(?=\r)',raw):
    frames[int(mid,16)].append(bytes.fromhex(data.decode()))
def values(i):
    return [struct.unpack('<f',b[:4])[0] for b in frames[i]]
def stats(expr):
    return [tuple(map(int,row)) for row in re.findall(expr,dbg)]
can=stats(rb'CAN rx=(\d+) tec=(\d+) rec=(\d+) bo=(\d+)')
motor=stats(rb'cmd=(\d+) us=(\d+) tlm=(\d+) ok=(\d+) err=(\d+) txdrop=(\d+)')
esc=stats(rb'ESC fresh=(\d+) rx=(\d+) crc=(\d+) edgeslots=(\d+)')
checks={}
for mid in [0x204,0x214,0x240]:
    n=len(frames[mid])
    checks[hex(mid)]=1900<=n<=2100
    print(hex(mid),n,round(3000/n,4) if n else None,'ms',frames[mid][:1])
checks['payload']=bool(frames[0x214]) and all(0<v<36.3 for v in values(0x214)) and all(-32768<=v<=32767 for v in values(0x204)) and all(b[:2] in (bytes(2),bytes([1,0]),bytes([1,5])) and not any(b[2:]) for b in frames[0x240])
checks['CAN errors']=len(can)>20 and all(not any(c[1:]) for c in can[4:]) and all(m[5]==motor[0][5] for m in motor)
print('CAN first/last',can[:1],can[-1:],'ESC',esc[-1:],'motor',motor[-1:])
if args.neutral:
    checks['rx']=len(can)>20 and can[-1][0]-can[0][0]==len(commands)==20
    checks['neutral/timeout']=len(motor)>20 and not motor[0][0] and any(m[0] for m in motor) and not any(m[0] for m in motor[-5:]) and all(m[1]==1500 for m in motor)
print(checks,out)
(out/'result.txt').write_text(str(checks)+'\n'+str({hex(k):len(v) for k,v in frames.items()})+'\n'+str(can)+'\n'+str(motor)+'\n'+str(esc))
if not all(checks.values()):raise SystemExit(1)
