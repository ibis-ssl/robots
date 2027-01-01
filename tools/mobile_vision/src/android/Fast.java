package local.ssl.home;
import static android.opengl.EGL14.*;
import static android.opengl.GLES20.*;

import android.app.*;
import android.graphics.SurfaceTexture;
import android.hardware.camera2.*;
import android.opengl.*;
import android.os.*;
import android.util.*;
import android.view.Surface;
import android.widget.TextView;
import java.nio.*;
import java.util.*;
public class Fast extends Activity {
  HandlerThread thread = new HandlerThread("highspeed", android.os.Process.THREAD_PRIORITY_DISPLAY);
  boolean raw, realtime;
  Handler h;
  TextView text;
  int fps, w, both, frames, n;
  long start, last, work;
  Link link = new Link();
  Vision v = new Vision();
  CameraDevice camera;
  CameraConstrainedHighSpeedCaptureSession session;
  CaptureRequest.Builder request;
  int exposure;
  SurfaceTexture st;
  Surface surface;
  volatile boolean closed;
  EGLDisplay display;
  EGLContext ctx;
  EGLSurface target;
  int program, tex;
  float[] matrix = new float[16];

  static class Slot {
    ByteBuffer pixels = ByteBuffer.allocateDirect(640 * 360 * 4);
    byte[] mask = new byte[640 * 360];
    boolean vp, preview;
    long t, sensor, entry;
    double cap;
  }
  // Measurement keeps work in order. Control can replace pending work before recognition.
  final ArrayDeque<Slot> pool = new ArrayDeque<>();
  final ArrayDeque<Slot> pending = new ArrayDeque<>();
  Thread recognizer = new Thread(this::consume, "Recognition");
  void consume() {
    android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_DISPLAY);
    try {
      while (true) {
        Slot f;
        synchronized (pool) {
          while (!closed && pending.isEmpty()) pool.wait();
          if (closed)
            return;
          f = pending.removeFirst();
        }
        if (f.vp == v.requestVP)
          recognize(f);
        synchronized (pool) {
          pool.add(f);
          pool.notifyAll();
        }
      }
    } catch (InterruptedException stop) {
      Thread.currentThread().interrupt();
    } finally {
      v.vp.close();
    }
  }

  byte[] rgba = new byte[640 * 360 * 4];
  void log(String s) {
    Log.i("P20Fast", s);
    runOnUiThread(() -> text.setText(link.prefix + s));
  }
  void cameraFailure(String reason) {
    log(reason);
    // Release a failed session so Reconnect can start a clean activity.
    runOnUiThread(() -> stopCamera(this::finish));
  }
  public void onCreate(Bundle b) {
    super.onCreate(b);
    getWindow().addFlags(128);
    text = new TextView(this);
    text.setTextSize(20);
    setContentView(text);
    fps = getIntent().getIntExtra("fps", 120);
    // Pixel 8 Pro keeps the same field of view at 120 and 240 fps.
    v.zoom = fps == 240 && !"husky".equals(Build.DEVICE) ? 1.445 : 1;
    v.vp.refinePatches = fps == 120 && "HW-01K".equals(Build.DEVICE);
    v.vp.verifyColors = "husky".equals(Build.DEVICE) || v.zoom > 1;
    // On Pixel the 720p stream avoids scaling a 1080p frame for the same mask.
    w = fps == 120 && !"husky".equals(Build.DEVICE) ? 1920 : 1280;
    raw = getIntent().getBooleanExtra("raw", false);
    for (int i = 0; i < 6; i++) pool.add(new Slot());
    recognizer.start();
    thread.start();
    h = new Handler(thread.getLooper());
    link.owner = this;
    link.vision = v;
    link.start();
    h.post(() -> {
      try {
        init();
      } catch (Exception e) {
        cameraFailure(e.toString());
      }
    });
  }
  // Drain the high-speed burst before closing the device or starting the next activity.
  Runnable afterClose;
  void stopCamera(Runnable next) {
    if (closed)
      return;
    closed = true;
    synchronized (pool) {
      pool.notifyAll();
    }
    link.finish();
    h.post(() -> {
      afterClose = next;
      if (session != null) {
        session.close();
        h.postDelayed(this::releaseCamera, 1500);
      } else
        releaseCamera();
    });
  }
  protected void onPause() {
    super.onPause();
    stopCamera(() -> {});
    finish();
  }
  void releaseCamera() {
    if (afterClose == null)
      return;
    Runnable next = afterClose;
    afterClose = null;
    if (camera != null)
      camera.close();
    if (surface != null)
      surface.release();
    if (st != null)
      st.release();
    if (display != null) {
      eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
      if (target != null)
        eglDestroySurface(display, target);
      if (ctx != null)
        eglDestroyContext(display, ctx);
      eglTerminate(display);
    }
    thread.quit();
    runOnUiThread(next);
  }
  int shader(int type, String src) {
    int id = glCreateShader(type);
    glShaderSource(id, src);
    glCompileShader(id);
    int[] ok = new int[1];
    glGetShaderiv(id, GL_COMPILE_STATUS, ok, 0);
    if (ok[0] == 0)
      throw new RuntimeException(glGetShaderInfoLog(id));
    return id;
  }
  FloatBuffer quad;
  void init() throws Exception {
    display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    int[] tmp = new int[2];
    eglInitialize(display, tmp, 0, tmp, 1);
    EGLConfig[] cfg = new EGLConfig[1];
    eglChooseConfig(display,
        new int[] {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, 4, EGL_ALPHA_SIZE, 8,
            EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_NONE},
        0, cfg, 0, 1, tmp, 0);
    ctx = eglCreateContext(
        display, cfg[0], EGL_NO_CONTEXT, new int[] {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE}, 0);
    target = eglCreatePbufferSurface(
        display, cfg[0], new int[] {EGL_WIDTH, 640, EGL_HEIGHT, 360, EGL_NONE}, 0);
    if (!eglMakeCurrent(display, target, target, ctx))
      throw new RuntimeException("EGL");
    glGenTextures(1, tmp, 0);
    tex = tmp[0];
    glBindTexture(36197, tex);
    glTexParameteri(36197, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(36197, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    program = glCreateProgram();
    glAttachShader(program,
        shader(GL_VERTEX_SHADER,
            "attribute vec2 p;varying vec2 uv;void "
            + "main(){gl_Position=vec4(p,0.,1.);uv=vec2(.5-.5*p.y,.5-.5*p.x);}"));
    // At 240 fps on Pixel 8 Pro the lightest patches have less colour contrast.
    boolean bright = fps == 240 && "husky".equals(Build.DEVICE);
    glAttachShader(program,
        shader(GL_FRAGMENT_SHADER,
            "#extension GL_OES_EGL_image_external : require\nprecision mediump float;uniform "
            + "samplerExternalOES t;varying vec2 uv;uniform mat4 m;uniform bool preview;float "
            + "mask(float dx){vec3 "
            + "c=texture2D(t,(m*vec4(uv.x,uv.y-dx/640.,0.,1.)).xy).rgb*255.;float "
            + "r=c.r,g=c.g,b=c.b;return "
            + "(r>105.&&b>90.&&r>g+" + (bright ? "32." : "40.")
            // Saturated green markers have little red after exposure compensation.
            + "&&b>g+22.?1.:g>135.&&g>r+28.&&r>" + (bright ? "52." : "77.")
            + "&&g>b+" + (bright ? "40." : "48.")
            + "?2.:r>155.&&g>140.&&r>b+17.&&g>b+16.&&r+18.>g?3.:0.)/255.;}void "
            + "main(){if(preview){gl_FragColor=texture2D(t,(m*vec4(uv,0.,1.)).xy);return;}gl_"
            + "FragColor=vec4(mask(-1.5),mask(-.5),mask(.5),mask(1.5));}"));
    glBindAttribLocation(program, 0, "p");
    glLinkProgram(program);
    glUseProgram(program);
    quad = ByteBuffer.allocateDirect(32).order(ByteOrder.nativeOrder()).asFloatBuffer();
    quad.put(new float[] {-1, -1, 1, -1, -1, 1, 1, 1});
    quad.position(0);
    glVertexAttribPointer(0, 2, GL_FLOAT, false, 0, quad);
    glEnableVertexAttribArray(0);
    glViewport(0, 0, 160, 360);
    glDisable(GL_DITHER);
    st = new SurfaceTexture(tex);
    st.setDefaultBufferSize(w, w * 9 / 16);
    surface = new Surface(st);
    st.setOnFrameAvailableListener(s -> {
      if (!closed)
        frame();
      else
        st.updateTexImage();
    }, h);
    CameraManager manager = (CameraManager) getSystemService(CAMERA_SERVICE);
    realtime = Integer.valueOf(CameraCharacteristics.SENSOR_INFO_TIMESTAMP_SOURCE_REALTIME)
                   .equals(manager.getCameraCharacteristics("0").get(
                       CameraCharacteristics.SENSOR_INFO_TIMESTAMP_SOURCE));
    log("opening " + fps);
    manager.openCamera("0", new CameraDevice.StateCallback() {
      public void onDisconnected(CameraDevice c) {
        c.close();
        cameraFailure("disconnected");
      }
      public void onError(CameraDevice c, int e) {
        c.close();
        cameraFailure("camera error " + e);
      }
      public void onOpened(CameraDevice c) {
        if (closed) {
          c.close();
          return;
        }
        camera = c;
        try {
          c.createConstrainedHighSpeedCaptureSession(
              Collections.singletonList(surface), new CameraCaptureSession.StateCallback() {
                public void onClosed(CameraCaptureSession s) {
                  releaseCamera();
                }
                public void onConfigureFailed(CameraCaptureSession s) {
                  cameraFailure("configure failed");
                }
                public void onConfigured(CameraCaptureSession session) {
                  if (closed) {
                    session.close();
                    return;
                  }
                  try {
                    Fast.this.session = (CameraConstrainedHighSpeedCaptureSession) session;
                    request = c.createCaptureRequest(CameraDevice.TEMPLATE_RECORD);
                    request.addTarget(surface);
                    request.set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, new Range<Integer>(fps, fps));
                    applyExposure(targetExposure());
                    start = System.nanoTime();
                    log("configured " + fps);
                  } catch (Exception e) {
                    cameraFailure(e.toString());
                  }
                }
              }, h);
        } catch (Exception e) {
          cameraFailure(e.toString());
        }
      }
    }, h);
  }
  // Pixel 8 Pro uses 1/6 EV steps. Leave the default MobileVision 120 exposure
  // unchanged and reduce clipping on the lighter patches in VP and at 240 fps.
  int targetExposure() {
    if (!"husky".equals(Build.DEVICE))
      return 0;
    return fps == 240 ? -5 : (v.requestVP ? -3 : 0);
  }
  void applyExposure(int value) throws CameraAccessException {
    if ("husky".equals(Build.DEVICE))
      request.set(CaptureRequest.CONTROL_AE_EXPOSURE_COMPENSATION, value);
    session.setRepeatingBurst(session.createHighSpeedRequestList(request.build()), null, h);
    exposure = value;
  }
  void frame() {
    long entry = SystemClock.elapsedRealtimeNanos();
    long t = System.nanoTime();
    double cap = System.currentTimeMillis() / 1000.;
    st.updateTexImage();
    int desired = targetExposure();
    if (desired != exposure) {
      try {
        applyExposure(desired);
      } catch (CameraAccessException | IllegalStateException | IllegalArgumentException e) {
        cameraFailure(e.toString());
      }
      return;
    }
    if (last == st.getTimestamp())
      return;
    last = st.getTimestamp();
    if (raw) {
      frames++;
      long dt = t - start;
      if (dt > 2000000000L) {
        log("raw " + fps + " fps " + frames * 1e9 / dt);
        start = t;
        frames = 0;
      }
      return;
    }
    st.getTransformMatrix(matrix);
    glUniformMatrix4fv(glGetUniformLocation(program, "m"), 1, false, matrix, 0);
    Slot f;
    synchronized (pool) {
      while (!closed && pool.isEmpty()) {
        try {
          pool.wait();
        } catch (InterruptedException e) {
          Thread.currentThread().interrupt();
          return;
        }
      }
      if (closed)
        return;
      f = pool.remove();
    }
    f.vp = v.requestVP;
    f.preview = link.wantFrame();
    f.entry = entry;
    f.sensor = realtime ? last : 0;
    f.t = t;
    f.cap = cap;
    ByteBuffer pixels = f.pixels;
    if (!f.vp) {
      glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
      pixels.clear();
      glReadPixels(0, 0, 160, 360, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
      pixels.rewind();
      pixels.get(f.mask);
    }
    if (f.vp || f.preview) {
      int loc = glGetUniformLocation(program, "preview");
      glUniform1i(loc, 1);
      glViewport(0, 0, 640, 360);
      glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
      pixels.clear();
      glReadPixels(0, 0, 640, 360, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
      glUniform1i(loc, 0);
      glViewport(0, 0, 160, 360);
      pixels.rewind();
    }
    synchronized (pool) {
      if (!link.preserve)
        while (!pending.isEmpty()) pool.add(pending.removeFirst());
      pending.addLast(f);
      pool.notifyAll();
    }
  }
  void recognize(Slot f) {
    long recognition = SystemClock.elapsedRealtimeNanos();
    long t = f.t;
    double cap = f.cap;
    ByteBuffer pixels = f.pixels;
    boolean sendImage = f.preview;
    v.select();
    if (f.vp != (v.engine != 0))
      return;
    if (v.engine == 1)
      v.vp.process(v, pixels, null);
    if (v.engine == 0) {
      v.mask = f.mask;
      v.components();
    }
    if (closed || v.requestVP != f.vp)
      return;
    int size = v.packet(++n, cap);
    link.push(v, size, f.sensor, f.entry, recognition);
    if (sendImage) {
      pixels.rewind();
      pixels.get(rgba);
      link.image(rgba, size);
    }
    if ((v.bits & 129) == 129)
      both++;
    frames++;
    work += System.nanoTime() - t;
    long elapsed = System.nanoTime() - start;
    if (elapsed >= 2000000000L) {
      log("engine=" + v.engine + " mask=" + v.bits);
      log((v.engine == 1          ? "Vision Processor "
                  : v.engine == 2 ? "VP ERROR "
                                  : "MobileVision ")
          + String.format(Locale.US,
              "mode=%d fps=%.2f frames=%d both=%d ms=%.2f 0=(%.1f,%.1f) 7=(%.1f,%.1f)", fps,
              frames * 1e9 / elapsed, frames, both, work / 1e6 / frames, v.x[0], v.y[0], v.x[7],
              v.y[7]));
      frames = both = 0;
      start = System.nanoTime();
      work = 0;
    }
  }
}
