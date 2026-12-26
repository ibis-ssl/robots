from pathlib import Path
import struct,sys,subprocess
cfg,filename=sys.argv[1:]
elf=Path("build")/cfg/"AtlasSubBoard_V1.elf"
ram=Path(filename).read_bytes()
sym={s[2]:int(s[0],16)-0x20000000 for line in subprocess.check_output(["arm-none-eabi-nm",str(elf)],text=True).splitlines() if len(s:=line.split())==3}
for name in "SystemCoreClock fault_line rgb_ready loop_pass loop_fail adc_ball adc_batt uwTick valid_frames errors speed".split():
    if name in sym:
        print(name,struct.unpack_from("<B" if name=="rgb_ready" else "<I",ram,sym[name])[0])
print(dict(zip("ticks missed ir0 ir1 mV pulse live ball".split(),struct.unpack_from("<IIiiii??",ram,sym["state"]))))
