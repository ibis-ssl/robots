import serial,time
def packet(duty,seq):
    if not isinstance(duty,int) or not -100<=duty<=100: raise ValueError("Duty out of range")
    b=bytes((213,90,128+duty,127-duty,seq%256))
    crc=0
    for v in b:
        crc^=v
        for _ in range(8):
            crc=((crc<<1)^(7 if crc&128 else 0))&255
    return b+bytes([crc])

if __name__=="__main__":
    with serial.Serial("COM167",115200,timeout=.15,write_timeout=.2) as s:
        for i in range(12):
            s.write(packet(0,i+51))
            time.sleep(.05)
        time.sleep(.4)
        print(*[x for x in s.read_all().splitlines() if x.startswith(b"Duty")],sep="\n")
