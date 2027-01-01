package local.ssl.home;
import android.graphics.*;
import android.net.*;
import java.io.*;
class Link extends Thread {
  Vision vision;
  private byte[] latest, picture, metadata;
  private volatile boolean done, preview, online;
  private volatile Closeable socket;
  volatile Wireless.Endpoint endpoint;
  android.app.Activity owner;
  volatile String prefix = "";
  private long next;
  // 1: legacy diagnostics, 2: every detection in order, 3: fresh reply per PC request.
  private int timing;
  private int replied;
  private boolean drain;
  private final java.util.ArrayDeque<byte[]> fifo = new java.util.ArrayDeque<>();
  private static final int CAPACITY = 4096;
  volatile boolean preserve;
  private int probe;
  private long probeReceived;
  private final android.os.Handler ui = new android.os.Handler(android.os.Looper.getMainLooper());
  private final Runnable stopIfOffline = () -> {
    if (!done && !online)
      owner.finish();
  };
  boolean wantFrame() {
    long now = android.os.SystemClock.elapsedRealtime();
    if (!preview || now < next)
      return false;
    next = now + 90;
    return true;
  }
  synchronized void image(byte[] pixels, int len) {
    picture = pixels.clone();
    metadata = java.util.Arrays.copyOf(vision.buf.array(), len);
    notifyAll();
  }
  synchronized void push(Vision v, int len, long sensor, long entry, long recognition) {
    if (!online || done || drain)
      return;
    byte[] packet;
    if (timing != 0) {
      // Diagnostic records are opt-in. Keep SSL packets and normal clients unchanged.
      long ready = android.os.SystemClock.elapsedRealtimeNanos();
      int mask = timing == 1 && v.engine == 0 ? v.bits : 0;
      int size = 57 + len + Integer.bitCount(mask) * 41;
      java.nio.ByteBuffer out = java.nio.ByteBuffer.allocate(size);
      out.put((byte) timing).putShort((short) size).putInt(probe).putLong(probeReceived).putLong(0);
      out.putLong(sensor).putLong(entry).putLong(recognition).putLong(ready).putShort((short) len);
      out.put(v.buf.array(), 0, len);
      for (int i = 0; i < 16; i++)
        if ((mask & (1 << i)) != 0) {
          out.put((byte) i);
          for (int j = 0; j < 5; j++) {
            Vision.Blob p = v.patches[5 * i + j];
            out.putFloat((float) p.x).putFloat((float) p.y);
          }
        }
      packet = out.array();
    } else
      packet = java.util.Arrays.copyOf(v.buf.array(), len);
    if (preserve) {
      // Backpressure instead of overwriting unsent detections on a slow link.
      Closeable conn = socket;
      while (fifo.size() >= CAPACITY && online && !done && !drain && socket == conn) {
        try {
          wait();
        } catch (InterruptedException e) {
          Thread.currentThread().interrupt();
          return;
        }
      }
      if (done || drain || !online || socket != conn)
        return;
      fifo.addLast(packet);
    } else {
      latest = packet;
    }
    notifyAll();
  }
  synchronized void finish() {
    done = true;
    ui.removeCallbacks(stopIfOffline);
    interrupt();
    notifyAll();
    try {
      if (socket != null)
        socket.close();
      if (endpoint != null)
        endpoint.close();
    } catch (Exception ignored) {
    }
  }
  void control(Closeable s, InputStream input) {
    try {
      DataInputStream in = new DataInputStream(input);
      while (!done && socket == s) {
        int value = in.readInt();
        if (socket != s)
          return;
        if (value < 0) {
          long received = android.os.SystemClock.elapsedRealtimeNanos();
          synchronized (this) {
            if (timing != 0 && socket == s) {
              probe = value & 0x7fffffff;
              probeReceived = received;
              notifyAll();
            }
          }
          continue;
        }
        // Only clients advertising periodic control updates get a read deadline.
        if ((value & (1 << 18)) != 0 && s instanceof javax.net.ssl.SSLSocket)
          ((javax.net.ssl.SSLSocket) s).setSoTimeout(8000);
        if (value == (1 << 30)) {
          synchronized (this) {
            if (socket != s || !preserve)
              return;
            drain = true;
            preview = false;
            picture = null;
            notifyAll();
          }
          continue;
        }
        int mode = (value >>> 20) & 255;
        if (mode != 0) {
          int current = owner.getIntent().getIntExtra("fps", 30);
          if (mode == 255 || ((mode == 30 || mode == 120 || mode == 240) && mode != current)) {
            owner.runOnUiThread(() -> {
              if (!done) {
                Runnable next = () -> {
                  if (mode != 255 && !owner.isFinishing())
                    owner.startActivity(Wireless.intent(owner, mode, endpoint != null));
                  owner.finish();
                };
                if (owner instanceof Fast)
                  ((Fast) owner).stopCamera(next);
                else {
                  ((Main) owner).releaseCamera();
                  next.run();
                }
              }
            });
            return;
          }
        }
        synchronized (this) {
          if (done || socket != s)
            return;
          int requested = (value & (1 << 29)) != 0 ? 3 : (value & (1 << 28)) != 0 ? 2
              : (value & (1 << 19)) != 0 ? 1 : 0;
          if (online && requested != timing)
            return; // delivery changes start a new stream, never mix two sessions
          timing = requested;
          preserve = timing == 2;
          vision.enabled = value & 65535;
          vision.requestVP = (value & 131072) != 0;
          preview = timing != 3 && (value & 65536) != 0;
          // An ADB tunnel can still accept local sockets after the PC process exits.
          // Only a complete control message counts as a successful reconnection.
          if (!online) {
            latest = picture = null;
            online = true;
            ui.removeCallbacks(stopIfOffline);
          }
        }
      }
    } catch (Exception ignored) {
    } finally {
      synchronized (this) {
        if (socket == s) {
          socket = null;
          notifyAll();
        }
      }
      try {
        s.close();
      } catch (Exception ignored) {
      }
    }
  }
  public void run() {
    android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_DISPLAY);
    boolean wifi = owner.getIntent().getBooleanExtra("wifi", false);
    // Allow time for first pairing. Never keep an unattended camera running indefinitely.
    ui.postDelayed(stopIfOffline, wifi ? 180000 : 30000);
    while (!done) {
      try {
        if (wifi) {
          try (Wireless.Endpoint ep = new Wireless.Endpoint(owner)) {
            endpoint = ep;
            prefix = "Wi-Fi " + ep.listener.getInetAddress().getHostAddress() + "   ";
            android.util.Log.i("MobileVisionWiFi", prefix);
            while (!done) {
              try (javax.net.ssl.SSLSocket s = (javax.net.ssl.SSLSocket) ep.listener.accept()) {
                socket = s;
                ep.authenticate(s);
                serve(s, s.getInputStream(), s.getOutputStream());
              } catch (Exception e) {
                if (!done)
                  android.util.Log.i("MobileVisionWiFi", e.toString());
              }
            }
          }
        } else
          try (LocalSocket s = new LocalSocket()) {
            socket = s;
            s.connect(new LocalSocketAddress("p20ssl"));
            serve(s, s.getInputStream(), s.getOutputStream());
            if (!done)
              sleep(250);
          }
      } catch (Exception e) {
        if (wifi && !done) {
          android.util.Log.e("MobileVisionWiFi", "setup", e);
          prefix = "Wi-Fi unavailable   ";
        }
        if (!done)
          try {
            sleep(500);
          } catch (Exception ignored) {
          }
      }
    }
  }
  void serve(Closeable s, InputStream input, OutputStream output) throws Exception {
    Bitmap bmp = null;
    preview = false;
    synchronized (this) {
      timing = 0;
      drain = false;
      preserve = false;
      fifo.clear();
      probe = replied = 0;
      probeReceived = 0;
      picture = null;
      latest = null;
    }
    new Thread(() -> control(s, input)).start();
    DataOutputStream stream = new DataOutputStream(output);
    try {
      while (!done) {
        byte[] b, pic, meta;
        synchronized (this) {
          while (!done && socket == s && !drain && (!online || (fifo.isEmpty() && latest == null && picture == null)
              || (timing == 3 && probe == replied)))
            wait();
          if (done || socket != s)
            return;
          b = drain && fifo.isEmpty() ? new byte[] {4, 0}
              : preserve ? fifo.pollFirst() : latest;
          latest = null;
          if (b != null && b[0] != 4 && timing >= 2) {
            // Only the newest position can answer a control request. No TCP backlog.
            replied = probe;
            java.nio.ByteBuffer.wrap(b).putInt(3, probe).putLong(7, probeReceived);
            notifyAll();
          }
          pic = fifo.isEmpty() ? picture : null;
          if (pic != null)
            picture = null;
          meta = metadata;
        }
        if (b != null) {
          if (b[0] >= 1 && b[0] <= 3)
            java.nio.ByteBuffer.wrap(b).putLong(15, android.os.SystemClock.elapsedRealtimeNanos());
          stream.write(b);
          if (b[0] == 4) {
            stream.flush();
            owner.runOnUiThread(() -> {
              if (owner instanceof Fast)
                ((Fast) owner).stopCamera(owner::finish);
              else {
                ((Main) owner).releaseCamera();
                owner.finish();
              }
            });
            return;
          }
        }
        if (preview && pic != null) {
          ByteArrayOutputStream bytes = new ByteArrayOutputStream();
          if (pic.length == 640 * 360 * 4) {
            if (bmp == null)
              bmp = Bitmap.createBitmap(640, 360, Bitmap.Config.ARGB_8888);
            bmp.copyPixelsFromBuffer(java.nio.ByteBuffer.wrap(pic));
            bmp.compress(Bitmap.CompressFormat.JPEG, 85, bytes);
          } else
            new YuvImage(pic, 17, 1280, 720, null)
                .compressToJpeg(new Rect(0, 0, 1280, 720), 82, bytes);
          ByteArrayOutputStream combined = new ByteArrayOutputStream();
          DataOutputStream frame = new DataOutputStream(combined);
          frame.writeByte(0);
          frame.writeInt(bytes.size() + 2 + meta.length);
          frame.writeShort(meta.length);
          frame.write(meta);
          bytes.writeTo(frame);
          combined.writeTo(stream);
        }
      }
    } finally {
      synchronized (this) {
        preview = false;
        if (!done && online)
          ui.postDelayed(stopIfOffline, 30000);
        online = false;
        preserve = false;
        if (!fifo.isEmpty())
          android.util.Log.w("MobileVision", "Disconnected with pending frames: " + fifo.size());
        fifo.clear();
        notifyAll();
        if (socket == s)
          socket = null;
      }
      if (bmp != null)
        bmp.recycle();
    }
  }
}
