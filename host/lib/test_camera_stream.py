"""色相境界とデバッグ配信の画像・座標の一致を実機なしで確認する。"""
import io
import struct
import threading
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from cm4.camera import cam_server_v3 as server
from host.lib import cm4_camera_client as client


class CameraTests(unittest.TestCase):
    def test_mode_permissions(self):
        api = server.app.test_client()
        self.assertTrue(api.get("/params").json["mode_switch"])
        self.assertEqual(api.post("/mode", json={"mode": "x"}).status_code, 400)
        with server.switch_lock:
            self.assertEqual(api.post("/mode", json={"mode": "fast"}).status_code, 409)

    def test_common_center(self):
        for wide, center, edge in ((False, (320, 240), (240, 300)),
                                   (True, (640, 360), (480, 480))):
            self.assertEqual(server.centered_coords(*center, wide), (0, 0))
            self.assertEqual(server.centered_coords(*edge, wide), (-40, 30))
            self.assertEqual(server.control_coords(0, 0, 0, wide), (0, 0, 0))
            values = server.control_coords(*edge, 33 if wide else 17, wide)
            self.assertEqual(values, (-40, 30, 8.25 if wide else 8.5))
            data = server.pack_local_camera_packet(*values, 60, wide)
            self.assertEqual(data[:7], struct.pack(">hhHB", -5120, 3840, 1056 if wide else 1088, 60))
            self.assertEqual(data[7:], bytes([128 + wide]))

    def test_switch_mode(self):
        api = server.app.test_client()
        requested = threading.Event()
        with patch.object(server, "requested_wide", requested):
            for mode, shape in (("wide", (720, 1280)), ("fast", (480, 640))):
                with patch.object(server, "debug_pair", (np.zeros(shape),)):
                    self.assertEqual(api.post("/mode", json={"mode": mode}).status_code, 200)
                    self.assertEqual(api.get("/params").json["mode"], mode)
                    self.assertEqual(requested.is_set(), mode == "wide")
            with patch.object(server.frame_ready, "wait_for", return_value=False):
                self.assertEqual(api.post("/mode", json={"mode": "wide"}).status_code, 504)
                self.assertFalse(requested.is_set())

    @patch.object(server.camera_accel, "Capture")
    def test_native_switch(self, capture):
        camera = capture.return_value
        requested = threading.Event()

        def consume(wide, frame):
            if wide:
                raise StopIteration
            requested.set()

        with patch.object(server, "requested_wide", requested), \
                patch.dict(server.os.environ, {"ORION_CAMERA_EXPOSURE": "78",
                                               "ORION_CAMERA_GAIN": "35",
                                               "ORION_CAMERA_POWER_LINE": "2"}), \
                patch.object(server.time, "monotonic", side_effect=[0, 2]), \
                patch.object(server, "queue_frame", side_effect=consume), \
                self.assertRaises(StopIteration):
            server.capture_native(0)
        self.assertEqual([c.args[0] for c in camera.start.call_args_list],
                         [(640, 480, 120), (1280, 720, 60)])
        self.assertEqual([c.args for c in camera.configure.call_args_list], [(2, 78, 35)] * 2)
        self.assertEqual([c.kwargs.get("discard", False) for c in camera.read.call_args_list],
                         [True, True, True, True, False] * 2)
        camera.close.assert_called_once()

    def test_switch_resolution(self):
        values = {cv2.CAP_PROP_FOURCC: cv2.VideoWriter_fourcc(*"MJPG")}

        class FakeCamera:
            def set(self, prop, value):
                values[prop] = value
                return True

            def get(self, prop):
                return values[prop]

        cap = FakeCamera()
        for wide, w, h, rate in ((False, 640, 480, 120.1), (True, 1280, 720, 60)):
            values[cv2.CAP_PROP_FPS] = rate
            server.switch_resolution(cap, wide)
            self.assertEqual(values[cv2.CAP_PROP_FRAME_WIDTH], w)
            self.assertEqual(values[cv2.CAP_PROP_FRAME_HEIGHT], h)
            self.assertEqual(values[cv2.CAP_PROP_CONVERT_RGB], 0)
        values[cv2.CAP_PROP_FPS] = 30
        with self.assertRaises(RuntimeError):
            server.switch_resolution(cap, False)

    def test_decode_and_ball(self):
        decoder = server.camera_accel.Decoder()
        self.addCleanup(decoder.close)
        for w, h, _ in server.MODES.values():
            for cx in (12, w // 2, w - 12):
                with self.subTest(w=w, cx=cx):
                    image = np.full((h, w, 3), (30, 130, 30), np.uint8)
                    cv2.circle(image, (cx, 200), 9, (0, 60, 230), -1)
                    packet = cv2.imencode(".jpg", image)[1]
                    self.assertIsNone(decoder.decode(packet, w // 2, h))
                    frame = decoder.decode(packet, w, h)
                    self.assertEqual(frame.shape, (h, w, 3))
                    x, y, area, radius, _ = server.detect_ball(frame)
                    self.assertAlmostEqual(x, cx, delta=2)
                    self.assertAlmostEqual(y, 200, delta=2)
                    self.assertGreater(area, 100)
                    self.assertAlmostEqual(radius, 9, delta=2)

    @patch.object(server.socket, "socket")
    @patch.object(server, "results")
    def test_out_of_order_results(self, results, sock):
        # 先に完了した新しい結果、遅れて届いた古い結果、旧モードの順。
        results.get.side_effect = [
            (2, False, None, (275, 391, 490, 17, None)),
            (1, False, None, (180, 300, 320, 14, None)),
            (3, True, None, (550, 660, 2300, 35, None)),
        ]
        with patch.object(server, "debug_pair", None), patch.object(server, "last_frame", None), \
                patch.object(server, "last_mask", None), patch.object(server, "detected", {}), \
                patch.object(server, "requested_wide", threading.Event()), self.assertRaises(StopIteration):
            server.detect_loop(None, 0, local_cam_addr=("127.0.0.1", 8890))
        sock.return_value.sendto.assert_called_once()
        packet, address = sock.return_value.sendto.call_args.args
        self.assertEqual(address, ("127.0.0.1", 8890))
        self.assertEqual(struct.unpack(">hhHBB", packet), (-2880, 9664, 1088, 0, 128))

    @patch.object(server.socket, "socket")
    @patch.object(server, "results")
    def test_wide_udp(self, results, sock):
        requested = threading.Event()
        requested.set()
        results.get.side_effect = [(3, True, None, (550, 660, 2300, 35, None))]
        with patch.object(server, "debug_pair", None), patch.object(server, "last_frame", None), \
                patch.object(server, "last_mask", None), patch.object(server, "detected", {}), \
                patch.object(server, "configure_multicast_interface"), \
                patch.object(server, "requested_wide", requested), self.assertRaises(StopIteration):
            server.detect_loop("224.5.10.107", 5107, local_cam_addr=("127.0.0.1", 8890))
        multicast, local = sock.return_value.sendto.call_args_list
        self.assertEqual(multicast.args[0], b"550.000,660.000,2300,0.0,1,-22.500,75.000")
        self.assertEqual(struct.unpack(">hhHBB", local.args[0]), (-2880, 9600, 1120, 0, 129))

    def test_control_coords(self):
        self.assertEqual(server.control_coords(0, 0, 0), (0, 0, 0))
        self.assertEqual(server.control_coords(639, 479, 17), (159.5, 119.5, 8.5))

    def test_mask_matches_opencv(self):
        img = np.random.default_rng(7).integers(0, 256, (240, 320, 3), dtype=np.uint8)
        for lo, hi in [([175, 150, 80], [12, 255, 255]), ([0, 0, 0], [25, 200, 220]),
                       ([35, 90, 10], [75, 255, 255])]:
            low, high = np.array(lo), np.array(hi)
            result = server.camera_accel.color_mask(img, low, high)
            with patch.object(server.camera_accel, "NEON", None):
                expected = server.camera_accel.color_mask(img, low, high)
            np.testing.assert_array_equal(result, expected)

    def test_single_largest_ball(self):
        mask = np.zeros((540, 960), np.uint8)
        self.assertEqual(server.select_ball(mask), (0, 0, 0, 0))
        cv2.circle(mask, (470, 434), 9, 255, -1)
        cv2.circle(mask, (539, 409), 20, 255, -1)
        self.assertEqual(server.select_ball(mask)[:2], (539, 409))

    def test_stream_skips_stale_pairs(self):
        raw = np.zeros((24, 32, 3), np.uint8)
        mask = raw[:, :, 0]
        with patch.object(server, "debug_pair", (raw, mask, 1, 1, 20)):
            stream = server.stream_pairs()
            self.assertEqual(struct.unpack("!IIHHI", next(stream)[:16])[2], 1)
            for x in (2, 3):
                with server.frame_ready:
                    server.debug_pair = raw, mask, x, 1, 20
                    server.frame_ready.notify_all()
            self.assertEqual(struct.unpack("!IIHHI", next(stream)[:16])[2], 3)
            stream.close()

    def test_wrapped_hue(self):
        hsv = np.zeros((32, 64, 3), dtype=np.uint8)
        hsv[:, :16] = 178, 230, 200
        hsv[:, 16:32] = 3, 230, 200
        hsv[:, 32:48] = 60, 230, 200
        hsv[:, 48:] = 178, 60, 200
        frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        with patch.object(server, "hsv_min", np.array([175, 150, 80])), \
                patch.object(server, "hsv_max", np.array([12, 255, 255])):
            mask = server.detect_ball(frame)[4]
            self.assertTrue(np.all(mask[:, :32] == 255))
            self.assertFalse(mask[:, 32:].any())
            server.hsv_min[0] = 0
            self.assertFalse(server.detect_ball(frame)[4][:, :16].any())
        encoded = cv2.imencode(".png", frame)[1].tobytes()
        bounds = client.estimate_hsv_params_from_frame_bytes(encoded, (0, 0, 32, 32))
        self.assertGreater(bounds["hsv_min"][0], bounds["hsv_max"][0])

    @patch("host.lib.cm4_camera_client.requests.get")
    def test_pair(self, get):
        raw = np.full((24, 32, 3), 95, dtype=np.uint8)
        mask = np.zeros((24, 32), dtype=np.uint8)
        mask[5:15, 3:12] = 255
        with patch.object(server, "debug_pair", (raw, mask, 7.375, 10.8125, 72)):
            response = server.app.test_client().get("/stream/pairs/v2", buffered=False)
            data = next(iter(response.response))
            response.close()
        get.return_value.__enter__.return_value.raw = io.BytesIO(data)
        jpg, png, coords = next(client.iter_frame_pairs(7))
        self.assertEqual(png[24], 1)
        self.assertEqual(coords, (7.375, 10.8125, 72))
        self.assertEqual(cv2.imdecode(np.frombuffer(jpg, np.uint8), 1).shape, raw.shape)
        np.testing.assert_array_equal(cv2.imdecode(np.frombuffer(png, np.uint8), 0), mask)

    @patch("host.lib.cm4_camera_client.requests.get")
    def test_legacy_pair(self, get):
        from unittest.mock import MagicMock
        missing, legacy = MagicMock(status_code=404), MagicMock(status_code=200)
        get.side_effect = [missing, legacy]
        legacy.__enter__.return_value.raw = io.BytesIO(struct.pack("!IIHHI", 1, 1, 55, 361, 70) + b"ab")
        self.assertEqual(next(client.iter_frame_pairs(7)), (b"a", b"b", (55, 361, 70)))
        missing.close.assert_called_once()
        self.assertTrue(get.call_args_list[0].args[0].endswith("/stream/pairs/v2"))
        self.assertTrue(get.call_args_list[1].args[0].endswith("/stream/pairs"))

    def test_fixed_point_precision(self):
        mask = np.zeros((480, 640), np.uint8)
        mask[210:230, 201:225] = 255
        x, y, area, radius = server.select_ball(mask)
        self.assertEqual((x, y), (212.5, 219.5))
        self.assertNotEqual(radius, int(radius))
        for wide in (False, True):
            for xy in [(x, y), (0, 0), (639.95, 479.91)]:
                values = server.control_coords(*xy, radius, wide)
                packet = server.pack_local_camera_packet(*values, 119.1, wide)
                decoded = struct.unpack(">hhHBB", packet)
                for actual, expected in zip(decoded, values):
                    self.assertLessEqual(abs(actual / 128 - expected), 1 / 256)

    @patch("host.lib.cm4_camera_client.requests.get")
    def test_invalid_stream(self, get):
        for size, error in ((15, EOFError), (2**30, ValueError)):
            get.return_value.__enter__.return_value.raw = io.BytesIO(
                struct.pack("!IIHHI", size, 1, 0, 0, 0))
            with self.assertRaises(error):
                next(client.iter_frame_pairs(7))
