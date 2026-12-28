"""Orion SubのbxCANをホスト上で模擬する。"""
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CC = shutil.which("clang") or shutil.which("gcc") or "C:/Program Files/LLVM/bin/clang.exe"
COMMON = """
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
"""

CAN = """
typedef union { uint8_t data[8]; float speed, voltage; } can_msg_buf_t;
typedef struct { uint32_t TIR, TDTR, TDLR, TDHR; } CAN_TxMailBox_TypeDef;
typedef struct { uint32_t TSR; CAN_TxMailBox_TypeDef sTxMailBox[3]; } Mock;
Mock bus;
struct { Mock *Instance; } hcan = {&bus};
#define CAN_TSR_RQCP0 1U
#define CAN_TSR_TXOK0 2U
#define CAN_TSR_TME0 (1U<<26)
#define CAN_TSR_TME2 (1U<<28)
#define CAN_TI0R_STID_Pos 21
#define CAN_TI0R_TXRQ 1U
#include "reports.inc"
static unsigned frames[3];
static void tick(uint32_t ms, uint16_t ball, const int16_t *speed, uint32_t ok, uint32_t busy) {
    // TSRの完了フラグを模擬。書込みでのクリアは次の呼出し時に反映する。
    bus.TSR = ((7U & ~busy)<<26) | ok;
    can_reports(ms,ball,speed,12.5f);
    for (unsigned i=0; i<3; ++i) {
        CAN_TxMailBox_TypeDef *b = &bus.sTxMailBox[i];
        if (!b->TIR) continue;
        assert(b->TDTR == 8 && !(busy & (1U<<i)));
        assert((b->TIR>>21) == (i==0 ? 0x240 : i==1 ? 0x204 : 0x214));
        ++frames[i]; b->TIR = 0;
    }
}
int main(void) {
    int16_t v = -77;
    tick(0,0,&v,0,0);
    assert(frames[0]==1 && frames[1]==1 && frames[2]==1);
    tick(0,0,NULL,0,0); // 全件失敗
    assert(frames[0]==2 && frames[1]==2 && frames[2]==1);
    tick(1,0,NULL,0x202,0);
    tick(1,1,NULL,0,0);
    tick(2,0x501,NULL,0,1); // 旧状態の送信中に位置が変化
    assert(frames[0]==3);
    tick(2,0x501,NULL,2,0);
    assert(bus.sTxMailBox[0].TDLR==0x501 && frames[0]==4);
    for (int t=3; t<100; ++t) tick(t,0x501,NULL,0x202,0);
    assert(frames[0]==10 && frames[1]==2 && frames[2]==1);
    tick(100,0x501,NULL,0x202,0);
    assert(frames[1]==3 && !bus.sTxMailBox[1].TDLR && frames[2]==2);
    for (int t=101; t<=202; ++t) tick(t,0x501,NULL,0x202,0);
    assert(frames[1]==3 && frames[2]==3);
    for (int i=0; i<6; ++i) tick(203+i/2,0,i?NULL:&v,0,0);
    assert(frames[1]==7 && speed_tx.dropped==1 && ball_tx.dropped==1);
    // 12秒は15、32、100 msの公倍数。正常な定常時の通知本数を確認する。
    memset(frames, 0, sizeof frames);
    for (unsigned i=0; i<24000; ++i) {
        tick(206+i/2,0,i%64==0 ? &v : NULL,0x202,0);
    }
    assert(frames[0]==800 && frames[1]==375 && frames[2]==120);
}
"""


def run(directory, source):
    path = directory / "test.c"
    path.write_text(COMMON + source, encoding="utf-8")
    exe = directory / "test.exe"
    subprocess.run([CC, "-std=c11", str(path), "-o", str(exe)], check=True)
    subprocess.run([exe], check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        code = (ROOT / "orion/sub/Core/Src/can.c").read_text(encoding="utf-8")
        reports = code[code.index("// bxCAN"):code.index("/* USER CODE END 1 */")]
        # 実機のTSRは1を書いた完了ビットだけを消し、他の空きビットを保持する。
        reports = reports.replace(
            "hcan.Instance->TSR = CAN_TSR_RQCP0 << (8U * slot);",
            "hcan.Instance->TSR &= ~(15U << (8U * slot));",
        )
        (folder / "reports.inc").write_text(reports, encoding="utf-8")
        run(folder, CAN)
        print("PASS Orion Sub CAN")
