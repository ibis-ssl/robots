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
  synchronized void push(Vision v, int len) {
    latest = java.util.Arrays.copyOf(v.buf.array(), len);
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
        // Only clients advertising periodic control updates get a read deadline.
        if ((value & (1 << 18)) != 0 && s instanceof javax.net.ssl.SSLSocket)
          ((javax.net.ssl.SSLSocket) s).setSoTimeout(8000);
        int mode = value >>> 20;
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
          vision.enabled = value & 65535;
          vision.requestVP = (value & 131072) != 0;
          preview = (value & 65536) != 0;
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
    boolean wifi = owner.getIntent().getBooleanExtra("wifi", false);
    // Allow time for first pairing. Never keep an unattended camera running indefinitely.
    ui.postDelayed(stopIfOffline, wifi ? 180000 : 30000);
    while (!done) {
      try {
        if (wifi) {
          try (Wireless.Endpoint ep = new Wireless.Endpoint(owner)) {
            endpoint = ep;
            prefix = "Wi-Fi " + ep.listener.getInetAddress().getHostAddress() + "   ";
            android.util.Log.i("HomeWifi", prefix);
            while (!done) {
              try (javax.net.ssl.SSLSocket s = (javax.net.ssl.SSLSocket) ep.listener.accept()) {
                socket = s;
                ep.authenticate(s);
                serve(s, s.getInputStream(), s.getOutputStream());
              } catch (Exception e) {
                if (!done)
                  android.util.Log.i("HomeWifi", e.toString());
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
          android.util.Log.e("HomeWifi", "setup", e);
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
      picture = null;
      latest = null;
    }
    new Thread(() -> control(s, input)).start();
    DataOutputStream stream = new DataOutputStream(output);
    try {
      while (!done) {
        byte[] b, pic, meta;
        synchronized (this) {
          while ((!online || (latest == null && picture == null)) && !done && socket == s) wait();
          if (done || socket != s)
            return;
          b = latest;
          latest = null;
          pic = picture;
          picture = null;
          meta = metadata;
        }
        if (b != null)
          stream.write(b);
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
        if (socket == s)
          socket = null;
      }
      if (bmp != null)
        bmp.recycle();
    }
  }
}
