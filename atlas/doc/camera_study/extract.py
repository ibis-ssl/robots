"""参照専用のAtlas STEPから配置済みの機構を抽出。元ファイルの変更は行わない。"""
import os
from pathlib import Path
import cadquery as cq

os.chdir(Path(__file__).resolve().parent)
source = Path('../../../../AtlasHardware/STEP/ATLAS_2026A_1226.step')
Path('research').mkdir(exist_ok=True)
# Fusion由来の同名部品をCadQueryで区別する。
original = cq.Assembly.add
def add(self, ob, **kw):
    name = kw.get('name', getattr(ob, 'name', ''))
    if name in self.objects:
        kw['name'] = name + '__' + str(len(self.children))
    return original(self, ob, **kw)

cq.Assembly.add = add
try:
    atlas = cq.Assembly.importStep(str(source))
finally:
    cq.Assembly.add = original
for i, obj in enumerate(atlas.children):
    if i in (0, 1, 2, 3, 5, 6, 8, 9, 12, 15, 16, 17, 18):
        print(i, obj.name)
        obj.toCompound().exportBrep(f'research/sub{i}.brep')
        for part in obj.children:
            if part.name.startswith(('バッテリーボックス', 'SUNPADOW', 'MOTOR_1410', 'ローラー')):
                part.toCompound().moved(obj.loc).exportBrep('research/'+part.name.split(':')[0]+'.brep')
            if i == 16:
                part.toCompound().moved(obj.loc).exportBrep(f'research/board{obj.children.index(part)}.brep')
