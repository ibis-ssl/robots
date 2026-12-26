"""Atlas motor test. Signed ESC command, 0% at 1500 us."""
import sys, time, ctypes, tkinter as tk
import serial
from motor_protocol import packet

class Duty:
    def __init__(self,w,port):
        self.w=w
        self.port=port
        self.serial=None
        self.value=self.seq=self.last=0
        self.buffer=b''
        self.sent={}
        self.ready=False
        self.actual=0
        w.title('Atlas  |  ESC Duty')
        w.configure(bg='#f3f6fa',padx=20,pady=16)
        w.resizable(False,False)
        w.option_add('*Font','{Yu Gothic UI} 11')
        tk.Label(w,text='Duty  (%)     −100 ～ +100',bg='#f3f6fa',fg='#213851').grid(row=0,column=0,columnspan=3,sticky='w')
        self.field=tk.Entry(w,font=('Consolas',21),width=6,justify='center')
        self.field.grid(row=1,column=0,pady=10)
        self.field.insert(0,'0')
        self.field.select_range(0,'end')
        self.field.focus_set()
        self.apply=tk.Button(w,text='適用',width=7,command=self.set_value,bg='#126259',fg='white',relief='flat')
        self.apply.grid(row=1,column=1,padx=10,sticky='ns')
        tk.Button(w,text='停止',width=7,command=self.stop,bg='#b42c41',fg='white',relief='flat').grid(row=1,column=2,sticky='ns')
        self.status=tk.Label(w,text='',bg='#f3f6fa',fg='#213851',anchor='w',width=32)
        self.status.grid(row=2,column=0,columnspan=3,sticky='ew')
        self.field.bind('<Return>',self.set_value)
        w.bind('<Escape>',self.stop)
        w.protocol('WM_DELETE_WINDOW',self.close)
        try:
            self.serial=serial.Serial(port,115200,timeout=0,write_timeout=.05)
            self.serial.reset_input_buffer()
        except OSError:pass
        self.tick()

    def reset(self):
        self.value=0
        self.field.delete(0,'end')
        self.field.insert(0,'0')
        self.field.select_range(0,'end')

    def stop(self,*args):
        self.reset()
        if self.serial and self.last:
            try:self.send()
            except OSError:self.offline()

    def set_value(self,*args):
        if not self.ready:return
        try:
            v=int(self.field.get())
            if abs(v)>100:raise ValueError()
        except ValueError:
            self.stop()
            self.w.bell()
            return
        if self.value*v<0 or self.actual*v<0:
            self.stop()
            return
        self.value=v
        self.field.select_range(0,'end')

    def send(self):
        self.seq=(self.seq+1)%256
        self.sent[self.seq]=time.monotonic()
        self.serial.write(packet(self.value,self.seq))

    def offline(self):
        self.reset()
        self.ready=False
        if self.serial:
            try:self.serial.close()
            except OSError:pass
        self.serial=None

    def tick(self):
        if self.serial:
            try:
                self.buffer+=self.serial.read(4096)
                while b'\n' in self.buffer:
                    line,self.buffer=self.buffer.split(b'\n',1)
                    if not line.startswith(b'Duty '):continue
                    try:
                        data=dict(x.split(b'=') for x in line.split()[1:])
                        ack,lock,stop,us=[int(data[k]) for k in (b'ack',b'lock',b'stop',b'us')]
                    except (ValueError,KeyError):continue
                    self.last=time.monotonic()
                    self.actual=(us-1500)//6
                    self.ready=not (lock or stop) and self.last-self.sent.get(ack,-1)<.3
                    if not self.ready and self.value:self.reset()
                self.buffer=self.buffer[-512:]
                if time.monotonic()-self.last>.3:
                    self.ready=False
                    if self.value:self.reset()
                elif self.last:self.send()
            except OSError:self.offline()
        self.apply.config(state='normal' if self.ready else 'disabled')
        msg=f'{self.port}    {self.actual} %    /    {1500+self.actual*6} µs' if self.ready else self.port+'    '+('応答待ち' if self.serial else '未接続')
        self.status.config(text=msg)
        self.w.after(35,self.tick)

    def close(self):
        self.stop()
        self.offline()
        self.w.destroy()

if __name__=='__main__':
    ctypes.windll.user32.SetProcessDPIAware()
    w=tk.Tk()
    app=Duty(w,next((x for x in sys.argv[1:] if x.upper().startswith('COM')),'COM167'))
    if '--check' in sys.argv:
        def check():
            print(app.ready,app.status['text'])
            app.close()
        w.after(1200,check)
    w.mainloop()
