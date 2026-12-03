import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from affiliate.publishers import (
    FacebookReelsPublisher,
    PublishError,
    Response,
    YouTubePublisher,
    build_publishers,
)


class FakeHttp:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, headers=None, data=None, json_body=None, timeout=300):
        self.calls.append(dict(method=method, url=url, headers=headers or {}, data=data, json=json_body))
        return self.responses.pop(0)


def ok(body=None, headers=None, status=200):
    import json

    return Response(status, headers or {}, json.dumps(body or {}).encode())


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.video = Path(self.tmp.name) / "v.mp4"
        self.video.write_bytes(b"0" * 2048)

    def test_youtube_flow(self):
        http = FakeHttp(
            [ok({"access_token": "tok"}), ok(headers={"location": "https://up.example/session"}), ok({"id": "VID1"})]
        )
        result = YouTubePublisher(http, "cid", "sec", "rt", "private").publish(self.video, "Tên", "Mô tả https://s.shopee.vn/x?af=1")
        self.assertEqual((result.post_id, result.url), ("VID1", "https://www.youtube.com/shorts/VID1"))
        token_call, start_call, upload_call = http.calls
        self.assertIn(b"refresh_token=rt", token_call["data"])
        self.assertEqual(start_call["headers"]["Authorization"], "Bearer tok")
        self.assertEqual(start_call["json"]["status"]["privacyStatus"], "private")
        self.assertFalse(start_call["json"]["status"]["selfDeclaredMadeForKids"])
        self.assertIn("#Shorts", start_call["json"]["snippet"]["title"])
        self.assertIn("https://s.shopee.vn/x?af=1", start_call["json"]["snippet"]["description"])
        self.assertEqual(upload_call["method"], "PUT")
        self.assertEqual(len(upload_call["data"]), 2048)

    def test_youtube_error_raises(self):
        http = FakeHttp([ok({"access_token": "tok"}), ok({"error": "quota"}, status=403)])
        with self.assertRaises(PublishError):
            YouTubePublisher(http, "a", "b", "c").publish(self.video, "t", "d")

    def test_facebook_flow(self):
        http = FakeHttp(
            [ok({"video_id": "123", "upload_url": "https://rupload.example/123"}), ok({"success": True}), ok({"success": True})]
        )
        result = FacebookReelsPublisher(http, "PAGE", "TOKEN").publish(self.video, "Tên", "Caption + link")
        self.assertEqual(result.url, "https://www.facebook.com/reel/123")
        start, upload, finish = http.calls
        self.assertEqual(start["json"]["upload_phase"], "start")
        self.assertEqual(upload["headers"]["file_size"], "2048")
        self.assertEqual(finish["json"]["upload_phase"], "finish")
        self.assertEqual(finish["json"]["video_state"], "PUBLISHED")
        self.assertEqual(finish["json"]["description"], "Caption + link")

    def test_facebook_missing_upload_url(self):
        http = FakeHttp([ok({"video_id": "1"})])
        with self.assertRaises(PublishError):
            FacebookReelsPublisher(http, "P", "T").publish(self.video, "t", "d")

    def test_build_publishers_reads_env_only(self):
        env = {"YT_CLIENT_ID": "a", "YT_CLIENT_SECRET": "b", "YT_REFRESH_TOKEN": "c"}
        with mock.patch.dict(os.environ, env, clear=True):
            publishers, unavailable = build_publishers(["youtube", "facebook", "tiktok"], FakeHttp([]))
        self.assertEqual(list(publishers), ["youtube"])
        self.assertIn("FB_PAGE_ID", unavailable["facebook"])
        self.assertIn("đăng tay", unavailable["tiktok"])


if __name__ == "__main__":
    unittest.main()
