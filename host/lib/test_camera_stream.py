"""色相境界とデバッグ配信の画像・座標の一致を実機なしで確認する。"""
import io
import struct
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from cm4.camera import cam_server_v3 as server
from host.lib import cm4_camera_client as client


class CameraTests(unittest.TestCase):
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
        with patch.object(server, "debug_pair", (raw, mask, 7, 10, 72)):
            response = server.app.test_client().get("/stream/pairs", buffered=False)
            data = next(iter(response.response))
            response.close()
        get.return_value.__enter__.return_value.raw = io.BytesIO(data)
        jpg, png, coords = next(client.iter_frame_pairs(7))
        self.assertEqual(coords, (7, 10, 72))
        self.assertEqual(cv2.imdecode(np.frombuffer(jpg, np.uint8), 1).shape, raw.shape)
        np.testing.assert_array_equal(cv2.imdecode(np.frombuffer(png, np.uint8), 0), mask)

    @patch("host.lib.cm4_camera_client.requests.get")
    def test_invalid_stream(self, get):
        for size, error in ((15, EOFError), (2**30, ValueError)):
            get.return_value.__enter__.return_value.raw = io.BytesIO(
                struct.pack("!IIHHI", size, 1, 0, 0, 0))
            with self.assertRaises(error):
                next(client.iter_frame_pairs(7))
