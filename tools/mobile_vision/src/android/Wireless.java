package local.ssl.home;
import android.app.Activity;
import android.content.Intent;
import android.net.wifi.WifiManager;
import android.security.keystore.*;
import java.io.*;
import java.net.*;
import java.security.*;
import java.util.*;
import javax.net.ssl.*;
public class Wireless extends Activity {
  public void onCreate(android.os.Bundle b) {
    super.onCreate(b);
    startActivity(intent(this, 120, true));
    finish();
  }
  static Intent intent(Activity a, int mode, boolean wifi) {
    return new Intent(a, mode == 30 ? Main.class : Fast.class)
        .putExtra("wifi", wifi)
        .putExtra("fps", mode);
  }
  static class Endpoint implements Closeable {
    final byte[] secret = new byte[32];
    final SSLServerSocket listener;
    WifiManager.WifiLock lock;
    Endpoint(Activity app) throws Exception {
      KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
      ks.load(null);
      String alias = "home-ssl-wifi-v2";
      if (ks.containsAlias("home-ssl-wifi"))
        ks.deleteEntry("home-ssl-wifi");
      if (!ks.containsAlias(alias)) {
        KeyPairGenerator gen = KeyPairGenerator.getInstance("EC", "AndroidKeyStore");
        gen.initialize(new KeyGenParameterSpec
                .Builder(alias, KeyProperties.PURPOSE_SIGN | KeyProperties.PURPOSE_VERIFY)
                .setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256,
                    KeyProperties.DIGEST_SHA384, KeyProperties.DIGEST_SHA512)
                .build());
        gen.generateKeyPair();
      }
      byte[] pin =
          MessageDigest.getInstance("SHA-256").digest(ks.getCertificate(alias).getEncoded());
      File pair = new File(app.getFilesDir(), "wifi.pair");
      if (pair.length() == 64) {
        try (DataInputStream in = new DataInputStream(new FileInputStream(pair))) {
          in.readFully(new byte[32]);
          in.readFully(secret);
        }
      } else
        new SecureRandom().nextBytes(secret);
      try (FileOutputStream file = app.openFileOutput("wifi.pair", 0)) {
        file.write(pin);
        file.write(secret);
      }
      KeyManagerFactory km = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());
      km.init(ks, null);
      SSLContext ssl = SSLContext.getInstance("TLS");
      ssl.init(km.getKeyManagers(), null, null);
      InetAddress addr = null;
      for (InetAddress a : Collections.list(NetworkInterface.getByName("wlan0").getInetAddresses()))
        if (a instanceof Inet4Address && a.isSiteLocalAddress())
          addr = a;
      if (addr == null)
        throw new IOException("No Wi-Fi IPv4 address");
      listener = (SSLServerSocket) ssl.getServerSocketFactory().createServerSocket();
      listener.setEnabledProtocols(new String[] {"TLSv1.2"});
      listener.setReuseAddress(true);
      listener.bind(new InetSocketAddress(addr, 19540), 2);
      WifiManager wm = (WifiManager) app.getApplicationContext().getSystemService(WIFI_SERVICE);
      // WIFI_MODE_FULL_LOW_LATENCY (API 29). We also build with android-28.
      int mode = android.os.Build.VERSION.SDK_INT >= 29 ? 4 : WifiManager.WIFI_MODE_FULL_HIGH_PERF;
      lock = wm.createWifiLock(mode, "MobileVision");
      lock.acquire();
    }
    void authenticate(SSLSocket s) throws Exception {
      s.setTcpNoDelay(true);
      s.setSoTimeout(4000);
      s.startHandshake();
      byte[] candidate = new byte[32];
      new DataInputStream(s.getInputStream()).readFully(candidate);
      if (!MessageDigest.isEqual(secret, candidate))
        throw new IOException("Unpaired");
      s.setSoTimeout(0);
    }
    public void close() throws IOException {
      if (lock != null && lock.isHeld())
        lock.release();
      listener.close();
    }
  }
}
