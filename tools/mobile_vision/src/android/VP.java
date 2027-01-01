package local.ssl.home;
import android.util.Log;
import java.nio.ByteBuffer;
class VP {
  private static native long create(boolean crop);
  private static native void free(long handle);
  private static native int run(
      long handle, ByteBuffer rgba, byte[] nv21, double time, int ids, float[] poses);
  private long handle;
  private int rejected;
  boolean verifyColors;

  // Guard against a tracked hypothesis retaining the wrong ID after glare.
  // Check only strong contradictory evidence. A missing patch is not a new ID.
  static boolean conflicts(ByteBuffer rgba, byte[] nv21, int id, double x, double y, double theta) {
    return conflicts(rgba, nv21, id, x, y, theta, 1.);
  }
  static boolean conflicts(ByteBuffer rgba, byte[] nv21, int id, double x, double y, double theta,
      double zoom) {
    // Native poses use full-frame coordinates even when the P20 stream is cropped.
    x = 640 + (x - 640) * zoom;
    y = 360 + (y - 360) * zoom;
    double c = Math.cos(theta) * 475 * zoom / 1450, s = Math.sin(theta) * 475 * zoom / 1450;
    // Near the edge a clipped satellite can be replaced by a false match.
    boolean edge = zoom > 1 && (x < 90 || x >= 1190 || y < 90 || y >= 630);
    for (int k = 0; k < 4; k++) {
      int u = (int) (x * .5 + c * Vision.F[k] - s * Vision.L[k]);
      int v = (int) (y * .5 - s * Vision.F[k] - c * Vision.L[k]);
      if (u < 2 || v < 2 || u >= 638 || v >= 358) {
        if (!edge)
          continue;
        if (u < -4 || v < -4 || u >= 644 || v >= 364)
          return true;
        u = Math.max(2, Math.min(637, u));
        v = Math.max(2, Math.min(357, v));
      }
      int pink = 0, green = 0;
      for (int j = v - 2; j <= v + 2; j++)
        for (int i = u - 2; i <= u + 2; i++) {
          int p = j * 640 + i;
          if (rgba != null) {
            int r = rgba.get(4 * p) & 255, g = rgba.get(4 * p + 1) & 255,
                b = rgba.get(4 * p + 2) & 255;
            if (r > g + 32 && b > g + 20)
              pink++;
            if (g > r + 28 && g > b + 35)
              green++;
          } else {
            // NV21 has one interleaved VU pair per 2 x 2 luma samples.
            int offset = 1280 * 720 + 2 * p;
            int cr = nv21[offset] & 255, cb = nv21[offset + 1] & 255;
            if (cr > 155 && cb > 130)
              pink++;
            if (cr < 110 && cb < 105)
              green++;
          }
        }
      boolean expectGreen = (Vision.CODES[id] & (1 << k)) != 0;
      if (edge && (expectGreen ? green : pink) < 10)
        return true;
      if ((expectGreen ? pink : green) >= 16)
        return true;
    }
    return false;
  }
  boolean refinePatches;
  private final double[] patchX = new double[5], patchY = new double[5];

  // At oblique angles VP can retain the ID but shift its pose by several
  // pixels. Refit a full, unambiguous set of markers in the current frame.
  boolean refine(Vision v, ByteBuffer image, int id) {
    double angle = v.angle[id], cx = v.x[id] / 2., cy = v.y[id] / 2.;
    double c = Math.cos(angle) * 475 / 1450, s = Math.sin(angle) * 475 / 1450;
    double dot = 0, cross = 0, sx = 0, sy = 0;
    for (int k = 4; k >= 0; k--) {
      int u = (int) Math.round(k == 4 ? cx : cx + c * Vision.F[k] - s * Vision.L[k]);
      int w = (int) Math.round(k == 4 ? cy : cy - s * Vision.F[k] - c * Vision.L[k]);
      if (u < 12 || u >= 628 || w < 12 || w >= 348)
        return false;
      boolean green = (Vision.CODES[id] & (1 << k)) != 0;
      int n = 0, x = 0, y = 0;
      for (int j = w - 12; j <= w + 12; j++)
        for (int i = u - 12; i <= u + 12; i++) {
          int p = (640 * j + i) * 4;
          int r = image.get(p) & 255, g = image.get(p+1) & 255, b = image.get(p+2) & 255;
          boolean match = k == 4 ? r > 155 && g > 140 && r > b + 15 && g > b + 14 && r + 18 > g
              : green ? g > 135 && g > r + 24 && g > b + 35 && r > 52
                      : r > 105 && b > 90 && r > g + 32 && b > g + 18;
          if (match) {
            n++;
            x += i;
            y += j;
          }
        }
      if (n < 32 || n > 425)
        return false;
      patchX[k] = (double) x / n + .5;
      patchY[k] = (double) y / n + .5;
      if (k == 4)
        continue;
      double dx = patchX[k] - patchX[4], dy = patchY[4] - patchY[k];
      dot += Vision.F[k] * dx + Vision.L[k] * dy;
      cross += Vision.F[k] * dy - Vision.L[k] * dx;
      sx += patchX[k];
      sy += patchY[k];
    }
    double fit = Math.atan2(cross, dot);
    if (Math.cos(fit - angle) < .97)
      return false;
    c = dot / 17000.;
    s = cross / 17000.;
    for (int k = 0; k < 4; k++) {
      double dx = patchX[k] - patchX[4] - c * Vision.F[k] + s * Vision.L[k];
      double dy = patchY[k] - patchY[4] + s * Vision.F[k] + c * Vision.L[k];
      if (dx * dx + dy * dy > 16)
        return false;
    }
    v.x[id] = (2 * patchX[4] + sx + 40 * c) / 3;
    v.y[id] = (2 * patchY[4] + sy - 40 * s) / 3;
    v.angle[id] = fit;
    return true;
  }

  private final float[] poses = new float[64];
  void close() {
    rejected = 0;
    if (handle != 0) {
      free(handle);
      handle = 0;
    }
  }
  void process(Vision v, ByteBuffer rgba, byte[] nv21) {
    v.bits = 0;
    try {
      if (handle == 0) {
        System.loadLibrary("homevp");
        handle = create(v.zoom > 1.1);
        if (handle == 0)
          throw new IllegalStateException("OpenCL initialization failed");
      }
      // Exclude a contradicted track for one frame so VP re-acquires from fresh points.
      int bits = run(handle, rgba, nv21, System.nanoTime() * 1e-9, v.enabled & ~rejected, poses);
      rejected = 0;
      if (bits < 0)
        throw new IllegalStateException("OpenCL execution failed");
      for (int i = 0; i < 16; i++)
        if ((bits & (1 << i)) != 0) {
          if (verifyColors &&
              conflicts(rgba, nv21, i, poses[i * 4], poses[i * 4 + 1], poses[i * 4 + 2], v.zoom)) {
            rejected |= 1 << i;
            continue;
          }
          v.x[i] = poses[i * 4];
          v.y[i] = poses[4 * i + 1];
          v.angle[i] = poses[4 * i + 2];
          v.score[i] = poses[4 * i + 3];
          if (refinePatches && rgba != null)
            refine(v, rgba, i);
        }
      v.bits = bits & ~rejected;
    } catch (LinkageError | RuntimeException e) {
      Log.e("MobileVisionVP", "engine unavailable", e);
      v.engine = 2;
      close();
    }
  }
}
