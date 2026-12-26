"""CANRush検出が汎用CDCやST-Link VCPを誤選択しないことを検証する。"""
import sys,unittest
from pathlib import Path
from types import SimpleNamespace
import _tool_paths
from dual_debug.transports import adapters

class DetectionTest(unittest.TestCase):
    def test_identified_adapter_only(self):
        rows=[SimpleNamespace(device='COM4',vid=0x0483,pid=0x5740,serial_number='AA123',description='CANRush'),SimpleNamespace(device='COM5',vid=0x0483,pid=0x5740,serial_number='OTHER',description='CDC'),SimpleNamespace(device='COM6',vid=0x0483,pid=0x374e,serial_number='AA123',description='ST-Link')]
        self.assertEqual([x['channel'] for x in adapters(rows)],['COM4'])
    def test_missing_metadata_is_not_a_can_adapter(self):
        row=SimpleNamespace(device='COM7',vid=None,pid=None,serial_number=None,description=None)
        self.assertEqual(adapters([row]),[])

if __name__=='__main__':unittest.main()
