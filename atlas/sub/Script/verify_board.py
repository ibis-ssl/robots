"""Record SWD verification and startup serial output on this Atlas fixture."""
import argparse,subprocess,serial,pathlib,time
p=argparse.ArgumentParser()
p.add_argument('config', choices=['Bench','Release','Linker','Motor'])
p.add_argument('--port',required=True)
p.add_argument('--sn',required=True)
p.add_argument('--write',action='store_true',help='Erase firmware pages, program the selected build, then reset')
p.add_argument('--replace-bootloader',action='store_true',help='Explicitly allow standalone SWD installation')
args=p.parse_args()
if args.write and not args.replace_bootloader:
    p.error('Standalone SWD write overwrites the CAN bootloader. Use Script/can_update.py or explicitly pass --replace-bootloader.')
if not args.sn.isalnum(): p.error('Invalid probe serial')
cfg=args.config
binary=pathlib.Path('build',cfg,'AtlasSubBoard_V1.bin')
data=binary.read_bytes()
if not 0<len(data)<=32768 or data[:4]!=bytes.fromhex("00800020"): raise ValueError("Check Atlas binary")
logdir=pathlib.Path('doc/logs')
logdir.mkdir(parents=True,exist_ok=True)
path=logdir/(cfg+'-'+time.strftime('%Y%m%d-%H%M%S'))
image=binary.as_posix()+' 0x08000000 bin'
cmd='adapter speed 1000; reset_config none; init; '
if args.write:
    cmd+='reset halt; flash write_image erase '+image+'; '
if not args.write: cmd+='halt; '
cmd+='dump_image '+path.as_posix()+'.bin 0x08000000 '+str(len(data))+('; shutdown' if args.write else '; resume; shutdown')
with serial.Serial(args.port,115200 if cfg=="Motor" else 2000000,timeout=3) as uart:
    proc=subprocess.run(['openocd','-f','interface/stlink.cfg' if args.write else 'interface/stlink-dap.cfg','-c','transport select '+('hla_swd' if args.write else 'dapdirect_swd')+'; adapter serial '+args.sn,'-f','target/stm32g4x.cfg','-c',cmd],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=35)
    path.with_suffix('.log').write_bytes(proc.stdout)
    print(proc.stdout.decode(errors='replace')[-500:])
    proc.check_returncode()
    if path.with_suffix('.bin').read_bytes()!=data: raise ValueError('Flash mismatch')
    if args.write:
        subprocess.run(['openocd','-f','interface/stlink.cfg','-c','transport select hla_swd; adapter serial '+args.sn,'-f','target/stm32g4x.cfg','-c','adapter speed 200; reset_config none; init; reset run; shutdown'],check=True,timeout=15)
    print('Verified',len(data),'bytes')
    out=uart.read(3000)
    path.with_suffix('.txt').write_bytes(out)
    print(out[:500].decode('ascii',errors='backslashreplace'))






