package local.ssl.home;
import java.nio.*;
import java.util.*;
class Vision {
  static class Blob {
    int color;
    double x, y;
    Blob(int c, int sx, int sy, int n) {
      color = c;
      x = 2. * sx / n + .5;
      y = 2. * sy / n + .5;
    }
    double dist(Blob b) {
      return Math.hypot(x - b.x, y - b.y);
    }
  }
  static final int W = 640, H = 360;
  byte[] mask = new byte[W * H];
  int[] queue = new int[W * H];
  ArrayList<Blob> blobs = new ArrayList<>();
  double[] x = new double[16], y = x.clone(), angle = x.clone();
  final VP vp = new VP();
  volatile boolean requestVP;
  int engine;
  void select() {
    if (!requestVP) {
      if (engine != 0)
        vp.close();
      engine = 0;
    } else if (engine == 0) {
      engine = 1;
      blobs.clear();
    }
    bits = 0;
  }
  volatile int enabled = 65535;
  double zoom = 1;
  static final int[] CODES = {4, 5, 7, 6, 8, 9, 11, 10, 15, 0, 12, 3, 13, 1, 14, 2};
  double[] score = new double[16];
  // Ordered, measured patch centres for the optional metrology stream.
  final Blob[] patches = new Blob[16 * 5];
  final Blob[] candidate = new Blob[4], bestPatches = new Blob[4];
  int bits;
  void detect(byte[] d, boolean pixel8Pro) {
    // In NV21, bright pink can be close to neutral U while V remains high.
    int minPinkU = pixel8Pro ? 124 : 136, minGreenY = pixel8Pro ? 125 : 150;
    int minYellowY = pixel8Pro ? 145 : 160;
    bits = 0;
    blobs.clear();
    for (int j = 0, k = 0, i = 1280 * 720; j < H; j++) {
      for (int l = 0; l < W; l++, k++, i += 2) {
        int v = d[i] & 255, u = d[i + 1] & 255;
        int a = d[j * 2560 + 2 * l] & 255;
        mask[k] = (byte) (a < 105                           ? 0
                : v > 155 && u > minPinkU                   ? 1
                : v < 110 && u < 105 && a > minGreenY       ? 2
                : v >= 119 && v < 155 && u < 109 && a > minYellowY ? 3
                                                            : 0);
      }
    }
    components();
  }
  void components() {
    bits = 0;
    blobs.clear();
    for (int i = 0; i < mask.length; i++) {
      byte c = mask[i];
      if (c == 0)
        continue;
      int count = 1, sx = 0, sy = 0;
      queue[0] = i;
      mask[i] = 0;
      for (int k = 0; k < count; k++) {
        int p = queue[k], u = p % W, r = p / W;
        sx += u;
        sy += r;
        if (u > 0 && mask[p - 1] == c) {
          mask[p - 1] = 0;
          queue[count++] = p - 1;
        }
        if (u < W - 1 && mask[p + 1] == c) {
          mask[p + 1] = 0;
          queue[count++] = p + 1;
        }
        if (r > 0 && mask[p - W] == c) {
          mask[p - W] = 0;
          queue[count++] = p - W;
        }
        if (r < H - 1 && mask[p + W] == c) {
          mask[p + W] = 0;
          queue[count++] = p + W;
        }
      }
      if (count >= 32 * zoom * zoom && count <= 425 * zoom * zoom) {
        Blob b = new Blob(c, sx, sy, count);
        b.x = 640 + (b.x - 640) / zoom;
        b.y = 360 + (b.y - 360) / zoom;
        blobs.add(b);
      }
    }
    Arrays.fill(score, Double.POSITIVE_INFINITY);
    for (Blob center : blobs)
      if (center.color == 3)
        match(center);
  }
  // Standard SSL pattern, in mm relative to the central patch.
  static final double[] F = {35, 35, -55, -55}, L = {55, -55, 35, -35};
  final Blob[] nearby = new Blob[16];
  void match(Blob center) {
    int n = 0;
    for (Blob b : blobs)
      if (b.color != 3) {
        double r = b.dist(center);
        if (r >= 26 && r <= 58 && n < nearby.length)
          nearby[n++] = b;
      }
    if (n < 4)
      return;
    double minimum = 206, bestX = 0, bestY = 0, bestAngle = 0;
    int chosen = -1;
    // Try both orders of each plausible rear pair. Score the complete rigid layout.
    for (int i = 0; i < n; i++)
      for (int j = 0; j < n; j++) {
        Blob a = nearby[i], b = nearby[j];
        double len = a.dist(b);
        if (len < 32 || len > 56)
          continue;
        double dx = (b.y - a.y) / len, dy = (b.x - a.x) / len;
        double scale = (a.dist(center) + b.dist(center)) / 130.;
        double error = 0;
        int green = 0;
        double cross = 0, dot = 0, sx = 0, sy = 0;
        for (int k = 0; k < 4; k++) {
          double px = center.x + scale * (F[k] * dx - L[k] * dy),
                 py = center.y - scale * (F[k] * dy + L[k] * dx);
          double best = 115;
          Blob found = null;
          for (int m = 0; m < n; m++) {
            Blob z = nearby[m];
            double du = z.x - px, dv = z.y - py, d = du * du + dv * dv;
            if (d < best) {
              best = d;
              found = z;
            }
          }
          if (found == null || (k == 2 && found != a) || (k == 3 && found != b)) {
            error = 999;
            break;
          }
          candidate[k] = found;
          error += best;
          if (found.color == 2)
            green |= 1 << k;
          double u = found.x - center.x, v = center.y - found.y;
          dot += F[k] * u + L[k] * v;
          cross += F[k] * v - L[k] * u;
          sx += found.x;
          sy += found.y;
        }
        if (error >= minimum)
          continue;
        int id = 0;
        while (CODES[id] != green) id++;
        System.arraycopy(candidate, 0, bestPatches, 0, 4);
        minimum = error;
        chosen = id;
        // Fuse central patch and four satellite centres without temporal lag.
        bestX = (2 * center.x + sx + 40 * dot / 17000.) / 6;
        bestY = (2 * center.y + sy - 40 * cross / 17000.) / 6;
        bestAngle = Math.atan2(cross, dot);
      }
    if (chosen < 0 || (enabled & (1 << chosen)) == 0 || minimum >= score[chosen])
      return;
    patches[5 * chosen] = center;
    System.arraycopy(bestPatches, 0, patches, 5 * chosen + 1, 4);
    score[chosen] = minimum;
    bits |= 1 << chosen;
    x[chosen] = bestX;
    y[chosen] = bestY;
    angle[chosen] = bestAngle;
  }
  // proto2 SSL_WrapperPacket, only yellow robot detections
  ByteBuffer buf = ByteBuffer.allocate(1024).order(ByteOrder.LITTLE_ENDIAN);
  void var(int n) {
    while (n >= 128) {
      buf.put((byte) (128 | n));
      n >>>= 7;
    }
    buf.put((byte) n);
  }
  void fl(int field, double v) {
    var(field * 8 + 5);
    buf.putFloat((float) v);
  }
  int packet(int frame, double time) {
    buf.clear();
    var(10);
    var(0);
    var(0);
    var(8);
    var(frame);
    var(17);
    buf.putDouble(time);
    var(25);
    buf.putDouble(System.currentTimeMillis() / 1000.);
    var(32);
    var(0);
    for (int i = 0; i < 16; i++)
      if ((enabled & bits & (1 << i)) != 0) {
        int height = i == 0 ? 100 : i == 7 ? 90 : 30;
        double scale = (1540. - height) / 950.;
        var(50);
        var(37);
        fl(1, engine == 1 ? score[i] : 1);
        var(16);
        var(i);
        fl(3, (x[i] - 640) * scale);
        fl(4, (360 - y[i]) * scale);
        fl(5, angle[i]);
        // Pixel fields refer to the visible frame on a 1280 x 720 grid.
        fl(6, 640 + (x[i] - 640) * zoom);
        fl(7, 360 + (y[i] - 360) * zoom);
        fl(8, height);
      }
    int len = buf.position() - 3;
    int size;
    if (len < 128) {
      System.arraycopy(buf.array(), 3, buf.array(), 2, len);
      buf.put(1, (byte) len);
      size = len + 2;
    } else {
      buf.put(1, (byte) (128 | (len & 127)));
      buf.put(2, (byte) (len >> 7));
      size = len + 3;
    }
    if (engine != 0) {
      System.arraycopy(buf.array(), 0, buf.array(), 2, size);
      buf.put(0, (byte) 24);
      buf.put(1, (byte) (engine == 1 ? 3 : 0));
      size += 2;
    }
    return size;
  }
}
