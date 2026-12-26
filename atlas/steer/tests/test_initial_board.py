"""初回導入の物理バンク退避、既存データ拒否、オプション変更境界を検証する。"""
import struct
import unittest

import _tool_paths
from firmware_tools.initial_board import prepare_initial_board, OPTR, DBANK, NSWBOOT0, NBOOT0


class InitialBoardTests(unittest.TestCase):
    def prepare(self, *, capacity=128, dual=True, data=False, mismatch=False, ready=False, device=0x469, rdp=0xAA):
        initial = 0xFFEFF8AA
        initial = (initial & ~0xFF) | rdp
        if not dual:
            initial &= ~DBANK
        if ready:
            initial = (initial & ~NSWBOOT0) | NBOOT0
        option = initial
        self.reads, self.writes = [], []

        def read(address, size, name):
            self.reads.append((address, size, name))
            if address == 0xE0042000:
                return struct.pack('<I', device)
            if address == 0x1FFF75E0:
                return struct.pack('<HH', capacity, 0)
            if address == OPTR:
                return struct.pack('<I', option) + b'\0' * 92
            return (b'\0' if data else b'\xff') * size

        def run(*args):
            nonlocal option
            self.writes.append(args)
            self.assertTrue(any(a == 0x08000000 for a, _, _ in self.reads))
            self.assertTrue(any(a == (0x08040000 if dual else 0x08010000) for a, _, _ in self.reads))
            if not mismatch:
                option = (option & ~(DBANK | NSWBOOT0)) | NBOOT0

        prepare_initial_board(read, run)
        return option

    def test_blank_dual_bank_prepares_and_verifies(self):
        self.assertEqual(self.prepare(), 0xFBAFF8AA)
        self.assertEqual(self.writes, [('-ob', 'DBANK=0', 'nSWBOOT0=0', 'nBOOT0=1')])
        self.assertEqual(self.reads[-1][2], 'option_registers_after.bin')

    def test_existing_dual_bank_data_never_changes_options(self):
        with self.assertRaisesRegex(RuntimeError, 'contains data'):
            self.prepare(data=True)
        self.assertEqual(self.writes, [])

    def test_option_mismatch_aborts(self):
        with self.assertRaisesRegex(RuntimeError, 'verification failed'):
            self.prepare(mismatch=True)

    def test_existing_single_bank_and_prepared_board_unchanged(self):
        for kwargs in ({'dual': False, 'data': True}, {'dual': False, 'ready': True}):
            self.prepare(**kwargs)
            self.assertEqual(self.writes, [])

    def test_larger_flash_not_converted(self):
        self.prepare(capacity=256)
        self.assertEqual(self.writes, [])
        self.assertEqual(len(self.reads), 3)

    def test_unknown_target_and_protected_board_refused(self):
        for kwargs in ({'device': 0x460}, {'capacity': 64}, {'rdp': 0xBB}):
            with self.assertRaises(RuntimeError):
                self.prepare(**kwargs)
            self.assertEqual(self.writes, [])


if __name__ == '__main__':
    unittest.main()
