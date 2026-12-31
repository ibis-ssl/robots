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
        }
      v.bits = bits & ~rejected;
    } catch (LinkageError | RuntimeException e) {
      Log.e("HomeVP", "engine unavailable", e);
      v.engine = 2;
      close();
    }
  }
}
