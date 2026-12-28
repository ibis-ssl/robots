"""主制約のみを再チェックする追加姿勢。"""
from fit import run, pose, cq
from pathlib import Path
import json
import sys

def alternative(code):
    args = {'A': (25,87,-72), 'B': (0,95,-79.5), 'C': (25,87,-72), 'D': (0,95,-72), 'E': (25,87,-72), 'F': (0,95,-79.5)}[code]
    r = run(code,*args,save=False)
    model, _, _ = pose(code,*args)
    cq.Assembly(name='Alternate_'+code).add(model).export(code+'_alt.step')
    Path(code+'_alt.json').write_text(json.dumps(r,indent=2)+'\n')

if __name__ == '__main__':
    alternative(sys.argv[1])
