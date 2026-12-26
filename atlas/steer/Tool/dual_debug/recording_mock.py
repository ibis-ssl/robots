"""シミュレーションを実機と明確に区別して共通ログへ記録するアダプター。"""
import time
from .recorder import make_recorder


class RecordingMock:
    def __init__(self,backend,recorder=None,log_dir=None):
        self.backend=backend;self.recorder,self.owns=make_recorder(recorder,log_dir,{'simulation':True})
        self.recorder.metadata(simulation=True);self.last_sample=0

    def __getattr__(self,name):return getattr(self.backend,name)

    def __setattr__(self,name,value):
        if name not in ('backend','recorder','owns','last_sample') and 'backend' in self.__dict__ and hasattr(self.backend,name):setattr(self.backend,name,value)
        else:object.__setattr__(self,name,value)

    def snapshot(self):
        state=self.backend.snapshot();state['transport']='mock'
        if time.monotonic()-self.last_sample>=.1:
            self.last_sample=time.monotonic();self.recorder.sample(state,{'simulation':True},self.recorder.now())
        state['logging']=self.recorder.status();return state

    def execute(self,operation,args=None):
        if operation in ('status','info'):return self.snapshot() if operation=='status' else self.backend.execute(operation,args)
        identity=self.recorder.operation(operation,args or {})
        with self.recorder.scope(identity):
            try:
                result=self.backend.execute(operation,args);self.recorder.event('command.accepted',operation=operation)
                return self.snapshot() if isinstance(result,dict) and 'axes' in result else result
            except Exception as error:
                self.recorder.event('command.rejected',operation=operation,error=str(error));self.recorder.trigger('command_rejected',error=str(error));raise

    def close(self):
        self.backend.close()
        if self.owns:self.recorder.close()
