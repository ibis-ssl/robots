package local.ssl.home;
import android.app.*;
import android.hardware.Camera;
import android.os.*;
import android.util.Log;
import android.view.*;
import android.widget.*;
import java.io.*;
public class Main extends Activity implements SurfaceHolder.Callback, Camera.PreviewCallback {
  Link link;
  Camera cam;
  TextView status;
  int w, h, n;
  long start;
  public void onCreate(Bundle b) {
    super.onCreate(b);
    getWindow().addFlags(128);
    v.vp.verifyColors = "husky".equals(Build.DEVICE);
    SurfaceView v = new SurfaceView(this);
    setContentView(v);
    v.getHolder().addCallback(this);
    status = new TextView(this);
    status.setBackgroundColor(0xb0000000);
    status.setTextSize(18);
    addContentView(status, new ViewGroup.LayoutParams(-2, -2));
  }
  public void surfaceCreated(SurfaceHolder holder) {
    try {
      // Only an authorised local ADB session can arm this one-shot request.
      if (new File(getFilesDir(), "still.request").delete()) {
        captureStill(holder);
        return;
      }
      link = new Link();
      link.owner = this;
      link.vision = v;
      link.start();
      cam = Camera.open(0);
      Camera.Parameters p = cam.getParameters();
      for (Camera.Size s : p.getSupportedPreviewSizes()) Log.i("MobileVision", s.width + "x" + s.height);
      w = 1280;
      h = 720;
      p.setPreviewSize(w, h);
      p.setPreviewFormat(17);
      for (int[] f : p.getSupportedPreviewFpsRange())
        Log.i("MobileVision", "range " + java.util.Arrays.toString(f));
      p.setFocusMode("continuous-video");
      cam.setParameters(p);
      Log.i("MobileVision", "fov " + p.getHorizontalViewAngle() + " " + p.getVerticalViewAngle());
      cam.setPreviewDisplay(holder);
      cam.setPreviewCallbackWithBuffer(this);
      for (int i = 0; i < 3; i++) cam.addCallbackBuffer(new byte[w * h * 3 / 2]);
      cam.startPreview();
      start = SystemClock.elapsedRealtime();
    } catch (Exception e) {
      status.setText(e.toString());
      Log.e("MobileVision", "camera", e);
      releaseCamera();
      finish();
    }
  }
  private void captureStill(SurfaceHolder holder) throws IOException {
    cam = Camera.open(0);
    Camera.Parameters p = cam.getParameters();
    Camera.Size best = java.util.Collections.max(p.getSupportedPictureSizes(),
        (a, b) -> Integer.compare(a.width * a.height, b.width * b.height));
    p.setPictureSize(best.width, best.height);
    p.setJpegQuality(100);
    p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
    cam.setParameters(p);
    cam.setPreviewDisplay(holder);
    cam.startPreview();
    status.setText("Calibration photo");
    Camera current = cam;
    status.postDelayed(() -> {
      if (cam != current)
        return;
      try {
        current.takePicture(null, null, (data, camera) -> {
          try (FileOutputStream out = openFileOutput("still.jpg", MODE_PRIVATE)) {
            out.write(data);
          } catch (IOException e) {
            Log.e("MobileVision", "still", e);
          } finally {
            finish();
          }
        });
      } catch (RuntimeException e) {
        Log.e("MobileVision", "capture", e);
        finish();
      }
    }, 2500);
    status.postDelayed(() -> {
      if (cam == current)
        finish();
    }, 12000);
  }
  public void surfaceChanged(SurfaceHolder a, int b, int c, int d) {}
  public void surfaceDestroyed(SurfaceHolder a) {
    releaseCamera();
  }
  void releaseCamera() {
    if (socket != null) {
      socket.close();
      socket = null;
    }
    v.vp.close();
    if (link != null)
      link.finish();
    if (cam != null) {
      cam.setPreviewCallbackWithBuffer(null);
      cam.release();
      cam = null;
    }
  }
  Vision v = new Vision();
  long[] us = new long[150], gaps = new long[150];
  long prev = 0, total = 0;
  int both = 0, zero = 0, seven = 0;
  java.net.DatagramSocket socket;
  java.net.DatagramPacket packet;
  int sent = 0;
  public void onPreviewFrame(byte[] data, Camera c) {
    long entry = SystemClock.elapsedRealtimeNanos();
    long t = System.nanoTime();
    double capture = System.currentTimeMillis() / 1000.;
    int i = n++ % 150;
    gaps[i] = prev == 0 ? 0 : (t - prev) / 1000;
    prev = t;
    v.select();
    if (v.engine == 1)
      v.vp.process(v, null, data);
    else if (v.engine == 0)
      v.detect(data, "husky".equals(Build.DEVICE));
    int len = v.packet(n, capture);
    link.push(v, len, 0, entry, entry);
    if (link.wantFrame())
      link.image(data, len);
    try {
      if (socket == null) {
        android.os.StrictMode.setThreadPolicy(
            new StrictMode.ThreadPolicy.Builder().permitNetwork().build());
        socket = new java.net.DatagramSocket();
        packet = new java.net.DatagramPacket(
            v.buf.array(), len, java.net.InetAddress.getByName("127.0.0.1"), 10006);
      }
      packet.setLength(len);
      socket.send(packet);
      sent++;
    } catch (Exception e) {
      if (i == 0)
        Log.e("MobileVision", "send", e);
    }
    us[i] = (System.nanoTime() - t) / 1000;
    total += us[i];
    if ((v.bits & 129) == 129)
      both++;
    if ((v.bits & 1) != 0)
      zero++;
    if ((v.bits & 128) != 0)
      seven++;
    if (i == 149) {
      long now = SystemClock.elapsedRealtime();
      java.util.Arrays.sort(us);
      java.util.Arrays.sort(gaps);
      BatteryManager bm = (BatteryManager) getSystemService(BATTERY_SERVICE);
      String msg = String.format(java.util.Locale.US,
          "n=%d fps=%.3f mean_us=%.1f p95_us=%d max_us=%d gap95_us=%d gapMax_us=%d id0=%d id7=%d "
          + "both=%d sent=%d current_uA=%d 0=(%.2f,%.2f,%.2f) 7=(%.2f,%.2f,%.2f)",
          n, 150000. / (now - start), total / 150., us[142], us[149], gaps[142], gaps[149], zero,
          seven, both, sent, bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CURRENT_NOW), v.x[0],
          v.y[0], Math.toDegrees(v.angle[0]), v.x[7], v.y[7], Math.toDegrees(v.angle[7]));
      Log.i("MobileVision", msg);
      status.setText(link.prefix
          + (v.engine == 1        ? "Vision Processor "
                  : v.engine == 2 ? "VP ERROR "
                                  : "MobileVision ")
          + msg);
      total = both = zero = seven = sent = 0;
      start = now;
    }
    c.addCallbackBuffer(data);
  }
}
