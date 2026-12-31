package local.ssl.home;
import java.util.*;
public class PatternTest {
  public static void main(String[] args) throws Exception {
    Random rand = new Random(42);
    int fails = 0;
    Vision v = new Vision();
    for (int i = 0; i < 16; i++)
      for (int a = 0; a < 360; a += 5) {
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
    // The same field position projects to a different pixel only on cropped cameras.
    v.zoom = 1.445;
    v.x[0] = 740;
    v.y[0] = 260;
    v.bits = 65535;
    int len = v.packet(40, 1.2);
    java.nio.file.Files.write(java.nio.file.Paths.get(args[0]), Arrays.copyOf(v.buf.array(), len));
  }
}
