"""Orion Mainの実装を切り出し、通常版と7番用の換算・回転・積算を検証する。"""

from pathlib import Path
import subprocess
import tempfile

SRC = Path(__file__).resolve().parents[1] / "Core/Src"
STUB = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#define MAIN_LOOP_CYCLE 500
#define OMNI_DIAMETER 0.056
#define SPEED_MOVING_AVERAGE_FILTER_BUF_SIZE 3
typedef struct {float yaw_rad;} imu_t;
typedef struct {
  float angle_rad[4], pre_angle_rad[4], angle_diff[4], rps[4], enc_noise_rad[4],
        enc_noise_sum_rad[4], enc_noise_peak_rad[4], enc_noise_max_rad[4], enc_noise_avg_rad[4];
  unsigned enc_noise_sample_cnt;
} motor_t;
typedef int ring_buffer_t;
#define enqueue(a,b) ((void)0)
#define sumNewestN(a,b) 0
"""
TEST = r"""
static void near(float a, float b) {assert(fabsf(a-b)<.00001f);}
int main(void) {
  imu_t imu={0};
  mouse_t mouse={0};
  mouse.raw[0]=-100;
  mouseOdometryUpdate(&mouse,&imu);
#ifdef ORION07_CALIBRATED
  near(mouse.odom[0],.0375586f);
  // Power v2の実測値。100カウントを2回積算する。
  mouseOdometryUpdate(&mouse,&imu);
  near(mouse.odom[0],.0751172f);
  const float x=-.0678f, y=.009f;
#else
  near(mouse.odom[0],.0176282f);
  const float x=.014102564f,y=0;
#endif
  mouse.raw[0]=0;
  imu.yaw_rad=M_PI/2;
  mouseOdometryUpdate(&mouse,&imu);
  near(mouse.global_vel[0],x+y);
  near(mouse.global_vel[1],y-x);
#ifdef ORION07_CALIBRATED
  // 光軸が中心の周りを+90度回ると地面座標で(+58.8, -76.8) mm。
  // 開始方位で変位を入力し、次のゼロ入力で方位だけ更新する。
  mouse_t pivot={0};
  imu.yaw_rad=0;
  pivot.raw[0]=-157;
  pivot.raw[1]=204;
  mouseOdometryUpdate(&pivot,&imu);
  imu.yaw_rad=M_PI/2;
  pivot.raw[0]=pivot.raw[1]=0;
  mouseOdometryUpdate(&pivot,&imu);
  assert(hypotf(pivot.odom[0],pivot.odom[1])<.00027f);
#endif
  for(int q=0;q<4;q++)for(int axis=0;axis<2;axis++){
    motor_t motor={0};
    omni_t omni={0};
    imu.yaw_rad=q*M_PI/2;
    omniOdometryUpdate(&motor,&omni,&imu);
#ifdef ORION07_CALIBRATED
    near(omni.global_odom_speed[0],0);
    near(omni.global_odom_speed[1],0);
#endif
    const float step=.1f/(sqrtf(2.f)*.028f*500);
    motor.angle_rad[1]=axis ? -step:step;
    motor.angle_rad[2]=-step;
    omniOdometryUpdate(&motor,&omni,&imu);
#ifdef ORION07_CALIBRATED
    float vx=axis?.0042784f:.0961265f, vy=axis?.0860249f:.0038979f;
#else
    float vx=axis?0:.1f, vy=axis?.1f:0;
#endif
    near(omni.local_odom_speed[0],vx);
    near(omni.local_odom_speed[1],vy);
    near(omni.global_odom_speed[0],vx*cosf(imu.yaw_rad)-vy*sinf(imu.yaw_rad));
    near(omni.global_odom_speed[1],vx*sinf(imu.yaw_rad)+vy*cosf(imu.yaw_rad));
    for(int i=0;i<2;i++) near(omni.odom[i]-omni.pre_odom[i],omni.global_odom_speed[i]/500);
  }
}
"""


def main():
    util = (SRC / "util.c").read_text(encoding="utf8")
    odom = (SRC / "odom.c").read_text(encoding="utf8")
    header = (SRC.parent / "Inc/management.h").read_text(encoding="utf8")
    code = (
        STUB
        + header[
            header.rindex(
                "typedef struct", 0, header.index("} mouse_t;")
            ) : header.index("} omni_t;") + 9
        ]
    )
    code += (
        "\n" + util[util.index("float normalizeAngle(") : util.index("float calcScalar(")]
    )
    code += (
        odom[odom.index("#define TWO_PI_F") : odom.index("void inntegOdomUpdate(")]
        + TEST
    )
    with tempfile.TemporaryDirectory() as folder:
        for flags in ([], ["-DORION07_CALIBRATED"]):
            exe = Path(folder) / "odom"
            subprocess.run(
                [
                    "gcc",
                    "-x",
                    "c",
                    "-",
                    "-Ofast",
                    "-Wall",
                    "-Werror",
                    *flags,
                    "-lm",
                    "-o",
                    exe,
                ],
                input=code.encode(),
                check=True,
            )
            subprocess.run([exe], check=True)
    print("Orion Main odometry: standard and Orion07 passed")


if __name__ == "__main__":
    main()
