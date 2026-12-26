// CM4の赤・橙のHSV判定。NEONで候補を絞り、OpenCVの8ビットHSVと同じ丸めで判定する。
#include <arm_neon.h>
#include <stdint.h>
#include <stddef.h>

// 対象のH範囲では必ずRが最大。H=0に丸められる無彩色も候補に残す。
void red_mask(const uint8_t *bgr, uint8_t *mask, size_t pixels,
              const uint8_t *lo, const uint8_t *hi) {
    int hdiv[256] = {0}, sdiv[256] = {0};
    for (int i = 1; i < 256; ++i) {
        hdiv[i] = ((30 << 12) + i / 2) / i;
        sdiv[i] = ((255 << 12) + i / 2) / i;
    }
    for (size_t i = 0; i < pixels; i += 16) {
        uint8x16x3_t p = vld3q_u8(bgr + 3 * i);
        uint8x16_t r = p.val[2];
        uint8x16_t red = vcgeq_u8(r, vmaxq_u8(p.val[0], p.val[1]));
        red = vandq_u8(red, vcgeq_u8(r, vdupq_n_u8(lo[2])));
        red = vandq_u8(red, vcleq_u8(r, vdupq_n_u8(hi[2])));
        if (!vmaxvq_u8(red)) {
            vst1q_u8(mask + i, vdupq_n_u8(0));
            continue;
        }
        vst1q_u8(mask + i, red);
        for (size_t j = i; j < i + 16; ++j) {
            if (!mask[j]) continue;
            int b = bgr[3*j], g = bgr[3*j+1], v = bgr[3*j+2];
            int d = v - (b < g ? b : g);
            int s = (d * sdiv[v] + 2048) >> 12;
            int h = ((g - b) * hdiv[d] + 2048) >> 12;
            if (h < 0) h += 180;
            int hue = lo[0] > hi[0] ? h >= lo[0] || h <= hi[0]
                                    : h >= lo[0] && h <= hi[0];
            mask[j] = (hue && lo[1] <= s && s <= hi[1]) ? 255 : 0;
        }
    }
}
