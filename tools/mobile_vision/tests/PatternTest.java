package local.ssl.home;
import java.util.*;
public class PatternTest {
  public static void main(String[] args) throws Exception {
    Random rand = new Random(42);
    int fails = 0;
    java.nio.ByteBuffer rgba = java.nio.ByteBuffer.allocate(640 * 360 * 4);
    byte[] nv21 = new byte[1280 * 720 * 3 / 2];
    Vision v = new Vision();
    for (int i = 0; i < 16; i++)
      for (int a = 0; a < 360; a += 5) {
        // Render all four fresh patch colours. A one-bit ID substitution must be rejected.
        double yaw = Math.toRadians(a);
        for (int k = 0; k < 4; k++) {
          double f = Vision.F[k], l = Vision.L[k];
          int u = (int) (320 + .3276 * (Math.cos(yaw) * f - Math.sin(yaw) * l));
          int w = (int) (180 - .3276 * (Math.sin(yaw) * f + Math.cos(yaw) * l));
          boolean green = (Vision.CODES[i] & (1 << k)) != 0;
          for (int y = w - 3; y <= w + 3; y++)
            for (int x = u - 3; x <= u + 3; x++) {
              rgba.putInt((640 * y + x) * 4, green ? 0x80ef55ff : 0xfa83dfff);
              int pos = 1280 * 720 + (640 * y + x) * 2;
              nv21[pos] = (byte) (green ? 80 : 182);
              nv21[pos + 1] = (byte) (green ? 82 : 148);
            }
        }
        if (VP.conflicts(rgba, null, i, 640, 360, yaw) || VP.conflicts(null, nv21, i, 640, 360, yaw))
          throw new AssertionError("valid pattern rejected");
        for (int other = 0; other < 16; other++)
          if (other != i && (!VP.conflicts(rgba, null, other, 640, 360, yaw) ||
                             !VP.conflicts(null, nv21, other, 640, 360, yaw)))
            throw new AssertionError("contradictory colour accepted");
        v.bits = 0;
        Arrays.fill(v.score, Double.POSITIVE_INFINITY);
        v.blobs.clear();
        double t = Math.toRadians(a), dx = Math.cos(t), dy = Math.sin(t);
        Vision.Blob center = new Vision.Blob(3, 320, 180, 1);
        for (int k = 0; k < 4; k++) {
          Vision.Blob z = new Vision.Blob(((Vision.CODES[i] >> k) & 1) + 1, 0, 0, 1);
          double sc = .615 + .05 * rand.nextDouble();
          z.x = center.x + sc * (Vision.F[k] * dx - Vision.L[k] * dy) + rand.nextGaussian();
          z.y = center.y - sc * (Vision.F[k] * dy + Vision.L[k] * dx) + rand.nextGaussian();
          v.blobs.add(z);
        }
        v.blobs.add(new Vision.Blob(1, 320, 205, 1));
        v.match(center);
        if (v.bits != (1 << i) || Math.cos(v.angle[i] - t) < .99) {
          fails++;
          System.out.println(i + " " + a + " " + v.bits + " " + Arrays.toString(v.score));
        }
      }
    System.out.println("1152 rotations with noise + clutter. failures " + fails);
    if (fails != 0)
      throw new AssertionError("pattern detection failed");
    // Pixel NV21 boundary cases: low-luma yellow and high-V pink near neutral U.
    for (int i = 0; i < 16; i++) {
      Arrays.fill(nv21, (byte) 0);
      for (int k = 0; k <= 4; k++) {
        boolean center = k == 4;
        boolean green = (Vision.CODES[i] & (1 << k)) != 0;
        int u = center ? 320 : 320 + (int) Math.round(.32 * Vision.F[k]);
        int w = center ? 180 : 180 - (int) Math.round(.32 * Vision.L[k]);
        for (int y = w - 4; y <= w + 4; y++)
          for (int x = u - 4; x <= u + 4; x++) {
            nv21[2560 * y + 2 * x] = (byte) (center ? 150 : 170);
            int pos = 1280 * 720 + (640 * y + x) * 2;
            nv21[pos] = (byte) (center ? 142 : green ? 80 : 185);
            nv21[pos + 1] = (byte) (center ? 79 : green ? 80 : 127);
          }
      }
      v.detect(nv21, true);
      if (v.bits != (1 << i))
        throw new AssertionError("Pixel NV21 ID " + i);
      v.detect(nv21, false);
      if (v.bits != 0)
        throw new AssertionError("Pixel thresholds leaked into P20 profile");
    }
    // Off-centre VP seed with a seven-degree yaw error on the P20 Pro.
    for (int a = 0; a < 360; a += 5) {
      Arrays.fill(rgba.array(), (byte) 0);
      double yaw = Math.toRadians(a);
      for (int k = 0; k <= 4; k++) {
        double f = k == 4 ? 0 : Vision.F[k], l = k == 4 ? 0 : Vision.L[k];
        int u = (int) (140 + .30 * (Math.cos(yaw) * f - Math.sin(yaw) * l));
        int w = (int) (250 - .30 * (Math.sin(yaw) * f + Math.cos(yaw) * l));
        boolean green = (Vision.CODES[7] & (1 << k)) != 0;
        for (int y = w - 5; y <= w + 5; y++)
          for (int x = u - 5; x <= u + 5; x++)
            rgba.putInt(4 * (y * 640 + x), k == 4 ? 0xffef88ff : green ? 0x80ef55ff : 0xfa83dfff);
      }
      v.x[7] = 277;
      v.y[7] = 503;
      v.angle[7] = yaw - Math.toRadians(7);
      if (!v.vp.refine(v, rgba, 7) || Math.cos(v.angle[7] - yaw) < Math.cos(Math.toRadians(2))
          || Math.hypot(v.x[7] - 280, v.y[7] - 500) > 2)
        throw new AssertionError("VP pose refinement " + a);
    }
    Arrays.fill(rgba.array(), (byte) 0);
    double before = v.angle[7];
    if (v.vp.refine(v, rgba, 7) || before != v.angle[7])
      throw new AssertionError("missing markers changed VP yaw");
    // Off-axis P20 crop: the first patch is pink for ID 0, green for ID 1.
    Arrays.fill(rgba.array(), (byte) 0);
    int px = (int) (320 + 1.445 * (-120 + 35 * 475. / 1450));
    int py = (int) (180 + 1.445 * (-65 - 55 * 475. / 1450));
    for (int j = py - 2; j <= py + 2; j++)
      for (int i = px - 2; i <= px + 2; i++) rgba.putInt((640 * j + i) * 4, 0xfa83dfff);
    if (VP.conflicts(rgba, null, 0, 400, 230, 0, 1.445) ||
        !VP.conflicts(rgba, null, 1, 400, 230, 0, 1.445))
      throw new AssertionError("crop colour check");
    if (!VP.conflicts(rgba, null, 0, 320, 150, 0, 1.445))
      throw new AssertionError("unconfirmed edge match");
    // The same field position projects to a different pixel only on cropped cameras.
    v.zoom = 1.445;
    v.x[0] = 740;
    v.y[0] = 260;
    v.bits = 65535;
    int len = v.packet(40, 1.2);
    java.nio.file.Files.write(java.nio.file.Paths.get(args[0]), Arrays.copyOf(v.buf.array(), len));
  }
}
