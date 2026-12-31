package local.ssl.home;
import android.util.Log;
import java.nio.ByteBuffer;
class VP {
  private static native long create(boolean crop);
  private static native void free(long handle);
  private static native int run(
      long handle, ByteBuffer rgba, byte[] nv21, double time, int ids, float[] poses);
  private long handle;
  private final float[] poses = new float[64];
  void close() {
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
      int bits = run(handle, rgba, nv21, System.nanoTime() * 1e-9, v.enabled, poses);
      if (bits < 0)
        throw new IllegalStateException("OpenCL execution failed");
      for (int i = 0; i < 16; i++)
        if ((bits & (1 << i)) != 0) {
          v.x[i] = poses[i * 4];
          v.y[i] = poses[4 * i + 1];
          v.angle[i] = poses[4 * i + 2];
          v.score[i] = poses[4 * i + 3];
        }
      v.bits = bits;
    } catch (LinkageError | RuntimeException e) {
      Log.e("HomeVP", "engine unavailable", e);
      v.engine = 2;
      close();
    }
  }
}
