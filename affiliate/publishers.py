"""Đăng bài qua API CHÍNH THỨC của từng nền tảng.

- YouTube Shorts: YouTube Data API v3 (videos.insert, resumable upload, OAuth refresh token).
- Facebook Reels: Graph API (video_reels, 3 bước start/upload/finish) cho Page.
- TikTok: không đăng tự động (cần app Content Posting được duyệt). Xuất gói đăng tay.

Bí mật chỉ đọc từ biến môi trường (GitHub Secrets). LƯU Ý: luồng gọi API được kiểm tra bằng
HTTP giả trong test; chưa kiểm chứng với tài khoản thật, hãy chạy thử với 1 bài trước.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

GRAPH_VERSION = "v21.0"


class PublishError(RuntimeError):
    pass


class MissingCredentials(PublishError):
    pass


@dataclass
class Response:
    status: int
    headers: dict
    body: bytes

    def json(self) -> dict:
        try:
            return json.loads(self.body.decode("utf-8") or "{}")
        except ValueError:
            return {}


class Http(Protocol):
    def request(
        self,
        method: str,
        url: str,
        headers: dict | None = None,
        data: bytes | None = None,
        json_body: dict | None = None,
        timeout: int = 300,
    ) -> Response: ...


class UrllibHttp:
    def request(self, method, url, headers=None, data=None, json_body=None, timeout=300):
        headers = dict(headers or {})
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json; charset=utf-8")
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                return Response(
                    response.status,
                    {k.lower(): v for k, v in response.headers.items()},
                    response.read(),
                )
        except urllib.error.HTTPError as error:
            return Response(
                error.code, {k.lower(): v for k, v in error.headers.items()}, error.read()
            )
        except urllib.error.URLError as error:
            raise PublishError(f"Lỗi mạng: {error.reason}") from error


@dataclass
class PostResult:
    post_id: str
    url: str


class Publisher(Protocol):
    platform: str

    def publish(self, video: Path, title: str, description: str) -> PostResult: ...


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise MissingCredentials(f"Thiếu secret {name}")
    return value


def _check(response: Response, step: str) -> dict:
    if not 200 <= response.status < 300:
        raise PublishError(f"{step} thất bại (HTTP {response.status}): {response.body[:300]!r}")
    return response.json()


class YouTubePublisher:
    platform = "youtube"

    def __init__(self, http: Http, client_id: str, client_secret: str, refresh_token: str, privacy: str = "public"):
        self.http = http
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.privacy = privacy

    @classmethod
    def from_env(cls, http: Http) -> "YouTubePublisher":
        return cls(
            http,
            _require("YT_CLIENT_ID"),
            _require("YT_CLIENT_SECRET"),
            _require("YT_REFRESH_TOKEN"),
            os.environ.get("YT_PRIVACY", "public").strip() or "public",
        )

    def _access_token(self) -> str:
        body = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode()
        response = self.http.request(
            "POST",
            "https://oauth2.googleapis.com/token",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=body,
        )
        token = _check(response, "Lấy access token YouTube").get("access_token")
        if not token:
            raise PublishError("YouTube không trả access_token")
        return token

    def publish(self, video: Path, title: str, description: str) -> PostResult:
        token = self._access_token()
        data = Path(video).read_bytes()
        metadata = {
            "snippet": {
                "title": (title[:90] + " #Shorts")[:100],
                "description": description[:4900],
                "categoryId": "22",
            },
            "status": {"privacyStatus": self.privacy, "selfDeclaredMadeForKids": False},
        }
        start = self.http.request(
            "POST",
            "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
            headers={
                "Authorization": f"Bearer {token}",
                "X-Upload-Content-Type": "video/mp4",
                "X-Upload-Content-Length": str(len(data)),
            },
            json_body=metadata,
        )
        _check(start, "Khởi tạo upload YouTube")
        location = start.headers.get("location")
        if not location:
            raise PublishError("YouTube không trả địa chỉ upload")

        upload = self.http.request(
            "PUT", location, headers={"Content-Type": "video/mp4"}, data=data, timeout=900
        )
        video_id = _check(upload, "Upload video YouTube").get("id")
        if not video_id:
            raise PublishError("YouTube không trả id video")
        return PostResult(video_id, f"https://www.youtube.com/shorts/{video_id}")


def fetch_youtube_stats(http: Http, video_ids: list[str]) -> dict[str, dict]:
    """Lượt xem/like THẬT từ YouTube Data API (videos.list). Cần YT_API_KEY hoặc YT_* OAuth."""
    if not video_ids:
        return {}
    api_key = os.environ.get("YT_API_KEY", "").strip()
    headers: dict = {}
    key_part = ""
    if api_key:
        key_part = f"&key={urllib.parse.quote(api_key)}"
    else:
        publisher = YouTubePublisher.from_env(http)
        headers["Authorization"] = f"Bearer {publisher._access_token()}"
    stats: dict[str, dict] = {}
    for start in range(0, len(video_ids), 50):
        batch = video_ids[start : start + 50]
        url = (
            "https://www.googleapis.com/youtube/v3/videos?part=statistics&id="
            + ",".join(batch)
            + key_part
        )
        data = _check(http.request("GET", url, headers=headers), "Lấy thống kê YouTube")
        for item in data.get("items", []):
            statistics = item.get("statistics", {})
            stats[item["id"]] = {
                "views": int(statistics.get("viewCount", 0)),
                "likes": int(statistics.get("likeCount", 0)),
            }
    return stats


class FacebookReelsPublisher:
    platform = "facebook"

    def __init__(self, http: Http, page_id: str, page_token: str):
        self.http = http
        self.page_id = page_id
        self.page_token = page_token

    @classmethod
    def from_env(cls, http: Http) -> "FacebookReelsPublisher":
        return cls(http, _require("FB_PAGE_ID"), _require("FB_PAGE_TOKEN"))

    def publish(self, video: Path, title: str, description: str) -> PostResult:
        data = Path(video).read_bytes()
        endpoint = f"https://graph.facebook.com/{GRAPH_VERSION}/{self.page_id}/video_reels"

        start = self.http.request(
            "POST", endpoint, json_body={"upload_phase": "start", "access_token": self.page_token}
        )
        info = _check(start, "Khởi tạo Reel")
        video_id, upload_url = info.get("video_id"), info.get("upload_url")
        if not video_id or not upload_url:
            raise PublishError("Facebook không trả video_id/upload_url")

        upload = self.http.request(
            "POST",
            upload_url,
            headers={
                "Authorization": f"OAuth {self.page_token}",
                "offset": "0",
                "file_size": str(len(data)),
            },
            data=data,
            timeout=900,
        )
        _check(upload, "Upload Reel")

        finish = self.http.request(
            "POST",
            endpoint,
            json_body={
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": description[:2000],
                "title": title[:100],
                "access_token": self.page_token,
            },
        )
        _check(finish, "Hoàn tất Reel")
        return PostResult(str(video_id), f"https://www.facebook.com/reel/{video_id}")


def build_publishers(platforms: list[str], http: Http | None = None) -> tuple[dict, dict]:
    """Trả về (publishers, lý do không dùng được theo nền tảng). TikTok luôn là gói đăng tay."""
    http = http or UrllibHttp()
    publishers: dict[str, Publisher] = {}
    unavailable: dict[str, str] = {}
    factories = {"youtube": YouTubePublisher.from_env, "facebook": FacebookReelsPublisher.from_env}
    for platform in platforms:
        factory = factories.get(platform)
        if factory is None:
            unavailable[platform] = "không có API đăng tự động, dùng gói đăng tay"
            continue
        try:
            publishers[platform] = factory(http)
        except MissingCredentials as error:
            unavailable[platform] = str(error)
    return publishers, unavailable
