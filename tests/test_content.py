import re
import unittest

from affiliate.content import (
    DISCLOSURE_TEXT,
    build_content,
    fold_hashtag,
    short_name,
    spoken_vnd,
)
from affiliate.models import Product

URL = "https://s.shopee.vn/fixture-abc123?af_id=987&utm_source=an_acc"


def make(**kwargs) -> Product:
    base = dict(
        product_id="P1",
        name="[Chính hãng] Bình giữ nhiệt 500ml Freeship 🔥",
        affiliate_url=URL,
        description="Giữ nhiệt tốt trong nhiều giờ, nắp kín, dễ vệ sinh.",
        price=199000,
        platform="shopee",
        category="Gia dụng",
    )
    base.update(kwargs)
    return Product(**base)


class HelpersTests(unittest.TestCase):
    def test_spoken_price(self):
        self.assertEqual(spoken_vnd(199000), "199 nghìn đồng")
        self.assertEqual(spoken_vnd(1299000), "1 triệu 299 nghìn đồng")
        self.assertEqual(spoken_vnd(2000000), "2 triệu đồng")

    def test_short_name_strips_noise(self):
        self.assertEqual(short_name("[Chính hãng] Bình giữ nhiệt 500ml Freeship 🔥"), "Bình giữ nhiệt 500ml")

    def test_hashtag_folding(self):
        self.assertEqual(fold_hashtag("Gia dụng"), "giadung")
        self.assertEqual(fold_hashtag("Đồ chơi"), "dochoi")


class ContentTests(unittest.TestCase):
    def test_affiliate_url_untouched_in_caption(self):
        pack = build_content(make())
        self.assertIn(URL, pack.caption)

    def test_disclosure_always_present(self):
        pack = build_content(make())
        self.assertIn(DISCLOSURE_TEXT, pack.caption)
        self.assertEqual(pack.scenes[-1].kind, "disclosure")

    def test_script_is_tts_clean(self):
        pack = build_content(make())
        self.assertNotRegex(pack.script_vi, r"https?://")
        self.assertNotRegex(pack.script_vi, "[\U00010000-\U0010ffff☀-➿]")

    def test_deterministic_per_product(self):
        self.assertEqual(build_content(make()).script_vi, build_content(make()).script_vi)

    def test_duration_reasonable_for_short_video(self):
        pack = build_content(make())
        self.assertTrue(10 <= pack.est_seconds <= 45, pack.est_seconds)

    def test_no_price_scene_without_price(self):
        pack = build_content(make(price=None))
        self.assertNotIn("price", [s.kind for s in pack.scenes])
        self.assertNotIn("💰", pack.caption)

    def test_risky_claims_flagged(self):
        pack = build_content(make(description="Hiệu quả 100%, giảm cân nhanh, cam kết hoàn tiền."))
        flags = " ".join(pack.flags)
        self.assertIn("RISKY_CLAIM", flags)

    def test_clean_description_has_no_risky_flag(self):
        pack = build_content(make())
        self.assertFalse([f for f in pack.flags if f.startswith("RISKY_CLAIM")])

    def test_no_invented_testimonials(self):
        text = build_content(make()).script_vi.lower()
        for phrase in ("mình đã dùng", "mình đã mua", "đã bán", "giảm giá", "khuyến mãi"):
            self.assertNotIn(phrase, text)

    def test_hashtags_limited_and_valid(self):
        pack = build_content(make())
        self.assertLessEqual(len(pack.hashtags), 6)
        for tag in pack.hashtags:
            self.assertRegex(tag, r"^#[a-z0-9]+$")


if __name__ == "__main__":
    unittest.main()
