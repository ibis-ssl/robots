"""Windowsの機体宛てWi-Fiで、呼び出したプログラムの間だけ定期スキャンを抑える。"""
from contextlib import contextmanager
import ctypes as ct
import socket
import sys

BACKGROUND_SCAN = 2
INTERFACE_STATE = 6
CONNECTED = 1


def _check(code):
    if code:
        raise ct.WinError(code)


class _Session:
    def __init__(self, target):
        if sys.platform != "win32":
            raise OSError("スキャン抑制はWindowsでのみ使用できます")
        # 宛先IPv4の経路にあるインターフェイス1台だけを対象にする。
        ip = ct.WinDLL("iphlpapi.dll")
        idx = ct.c_uint32()
        luid = ct.c_uint64()
        self.guid = (ct.c_uint32 * 4)()
        addr = ct.c_uint32.from_buffer_copy(socket.inet_aton(target))
        _check(ip.GetBestInterface(addr, ct.byref(idx)))
        _check(ip.ConvertInterfaceIndexToLuid(idx, ct.byref(luid)))
        _check(ip.ConvertInterfaceLuidToGuid(ct.byref(luid), ct.byref(self.guid)))
        self.wlan = ct.WinDLL("wlanapi.dll")
        self.handle = ct.c_void_p()
        version = ct.c_uint32()
        _check(self.wlan.WlanOpenHandle(2, None, ct.byref(version), ct.byref(self.handle)))

    def read(self, code):
        length = ct.c_uint32()
        ptr = ct.c_void_p()
        _check(self.wlan.WlanQueryInterface(self.handle, ct.byref(self.guid), code, None,
                                            ct.byref(length), ct.byref(ptr), None))
        try:
            if not ptr or length.value != 4:
                raise OSError("Wi-Fiの状態を確認できません")
            return ct.cast(ptr, ct.POINTER(ct.c_uint32)).contents.value
        finally:
            self.wlan.WlanFreeMemory(ptr)

    def request(self, enabled):
        flag = ct.c_int(int(enabled))
        _check(self.wlan.WlanSetInterface(self.handle, ct.byref(self.guid), BACKGROUND_SCAN,
                                          ct.sizeof(flag), ct.byref(flag), None))

    def close(self):
        _check(self.wlan.WlanCloseHandle(self.handle, None))


@contextmanager
def pause_scan(target):
    """既に抑制されていた場合は変更しない。終了時はハンドルも閉じる。"""
    session = _Session(target)
    try:
        if session.read(INTERFACE_STATE) != CONNECTED:
            raise OSError("機体への経路が接続中のWi-Fiではありません")
        if not session.read(BACKGROUND_SCAN):
            print("Wi-Fiの定期スキャンはすでに停止しています。変更しません。")
            yield
            return
        session.request(False)
        try:
            if session.read(BACKGROUND_SCAN):
                raise OSError("Wi-Fiの定期スキャンを停止できませんでした")
            print(f"{target} 宛てのWi-Fiで一時的に定期スキャンを抑制します", flush=True)
            yield
            if session.read(INTERFACE_STATE) != CONNECTED or session.read(BACKGROUND_SCAN):
                raise OSError("計測中にWi-Fiの接続状態またはスキャン設定が変化しました")
        finally:
            if session.read(INTERFACE_STATE) == CONNECTED:
                session.request(True)
                if session.read(BACKGROUND_SCAN):
                    print("Wi-Fiの定期スキャンの復帰を確認しました", flush=True)
                else:
                    print("抑制要求を解除しましたが、スキャンはまだ停止中です", file=sys.stderr)
    finally:
        session.close()
