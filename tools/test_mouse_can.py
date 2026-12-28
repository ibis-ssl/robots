"""ADNS3080のSPIとOrion SubのbxCANをホスト上で模擬する。"""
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

SPI = """
#define SystemCoreClock 72000000U
#define CoreDebug_DEMCR_TRCENA_Msk 1
#define DWT_CTRL_CYCCNTENA_Msk 1
#define CoreDebug (&debug)
#define DWT (&counter)
#define CYCCNT ticks++
struct { unsigned DEMCR; } debug;
struct { unsigned CTRL, ticks; } counter;
#define HAL_OK 0
#define HAL_Delay(ms) ((void)0)
#define HAL_GPIO_WritePin(port,pin,state) ((void)0)
#define p(...) ((void)0)
int hspi1;
unsigned command, phase, started;
uint8_t config = 9, motion = 0x81;
bool refuse;
int HAL_SPI_TransmitReceive(int *spi, uint8_t *tx, uint8_t *rx, int n, int timeout) {
    if (timeout == 1000) return 0; // リセット前の空転送
    if (!phase && n == 2) {
        assert(tx[0] == 0x8a && tx[1] == 0x19);
        if (!refuse) config = tx[1];
    } else if (!phase) {
        assert(n == 1);
        command = *tx; started = counter.ticks; phase = 1;
    } else {
        assert(counter.ticks-started >= 75*72);
        phase = 0;
        if (command == 0) *rx = 0x17;
        else if (command == 10) *rx = config;
        else {
            assert(command == 0x50 && n == 7);
            memcpy(rx, (uint8_t[]){motion,128,127,43,1,2,3}, 7);
        }
    }
    return 0;
}
#include "adns3080.c"
int main(void) {
    refuse = true; assert(!init_ADNS3080());
    refuse = false; assert(init_ADNS3080());
    assert(update_ADNS3080() && delta_x == -128 && delta_y == 127 && quality == 43);
    motion = 0x11;
    assert(update_ADNS3080() && !delta_x && !delta_y && mouse_overflows == 1);
    motion = 0x80;
    assert(!update_ADNS3080() && mouse_read_errors == 1);
}
"""

# 1カウント73 CPUクロックのTIM1と、32 bit周回をまたぐDWTを模擬する。
PERIOD = """
#define SystemCoreClock 72000000U
static uint32_t cycles = UINT32_MAX - 7200000U, first, last, samples;
static int delivered, delivered_y;
static unsigned timer;
static bool update_ADNS3080(void) {
    if (!samples) first = cycles;
    else assert(cycles-last > 72000U && cycles-last < 216000U);
    last = cycles;
    ++samples;
    timer += 155;
    cycles += 155*73;
    return true;
}
#define get_DeltaX_ADNS3080() 100
#define get_DeltaY_ADNS3080() (-100)
#define get_Qualty_ADNS3080() 45
static bool sendCanMouse(int16_t x,int16_t y,unsigned q) {
    assert(x>0 && y<0 && q==45);
    if (samples<=340) return false;
    delivered += x; delivered_y += y;
    return true;
}
#include "period.inc"
int main(void) {
    simulate();
    assert(samples==4999 || samples==5000);
    assert(delivered==100*(int)samples && delivered_y==-delivered);
    assert((last-first)/(samples-1) >= 143980 && (last-first)/(samples-1) <= 144020);
}
"""


def scheduler(folder, model):
    main = (ROOT / model / "power/Core/Src/main.c").read_text(encoding="utf-8")
    start = main.index("static int16_t mouse_chunk(")
    chunk = main[start:main.index("\n}", start)+2]
    start = main.index("  const uint32_t mouse_period")
    init = main[start:main.index("  // 32kHz", start)].replace("DWT->CYCCNT", "cycles")
    start = main.index("    while (htim1.Instance->CNT < 2000)")
    loop = main[start:main.index("    updateADCs();", start)]
    loop = loop.replace("htim1.Instance->CNT", "timer").replace("DWT->CYCCNT", "cycles")
    loop = loop.replace("while (timer < 2000)", "for (;timer < 2000; ++timer,cycles+=73)")
    # 各保護周期の先頭で約100 µsを消費すると仮定。約10秒分。
    body = chunk + "\nstatic void simulate(void) {\n" + init + """
    timer = 1000;
    for (int i=0;i<9863;i++) {
        timer += 100; cycles += 7300;
    """ + loop + "}}"
    (folder / "period.inc").write_text(body, encoding="utf-8")
    run(folder, PERIOD)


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
        for header in ("adns3080.h", "main.h"):
            (folder / header).touch()
        for model in ("orion", "atlas"):
            shutil.copy(ROOT / model / "power/Core/Src/adns3080.c", folder)
            run(folder, SPI)
            scheduler(folder, model)
            print("PASS", model, "ADNS3080")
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
