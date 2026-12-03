import unittest

from affiliate.models import Product, parse_money, parse_percent


class ParseMoneyTests(unittest.TestCase):
    def test_vietnamese_formats(self):
        self.assertEqual(parse_money("199.000đ"), 199000)
        self.assertEqual(parse_money("1.299.000₫"), 1299000)
        self.assertEqual(parse_money("1,299,000"), 1299000)
        self.assertEqual(parse_money("199k"), 199000)
        self.assertEqual(parse_money("1,2tr"), 1200000)
        self.assertEqual(parse_money("10k+"), 10000)
        self.assertEqual(parse_money(250000), 250000)

    def test_invalid_returns_none(self):
        self.assertIsNone(parse_money(""))
        self.assertIsNone(parse_money(None))
        self.assertIsNone(parse_money("liên hệ"))

    def test_percent(self):
        self.assertEqual(parse_percent("8%"), 8.0)
        self.assertEqual(parse_percent("8"), 8.0)
        self.assertAlmostEqual(parse_percent("0.08"), 8.0)
        self.assertIsNone(parse_percent("abc"))


class ProductTests(unittest.TestCase):
    URL = "https://s.shopee.vn/fixture-abc123?af_id=987&utm_source=an_acc"

    def record(self, **overrides):
        base = {
            "product_id": "P1",
            "product_name": "Ốp lưng điện thoại",
            "affiliate_url": self.URL,
            "price": "99.000đ",
        }
        base.update(overrides)
        return base

    def test_url_kept_verbatim(self):
        product = Product.from_record(self.record(affiliate_url=f"  {self.URL}  "))
        self.assertTrue(product.valid)
        self.assertEqual(product.affiliate_url, self.URL)

    def test_platform_inferred_from_host(self):
        self.assertEqual(Product.from_record(self.record()).platform, "shopee")
        lazada = self.record(affiliate_url="https://c.lazada.vn/t/fixture")
        self.assertEqual(Product.from_record(lazada).platform, "lazada")

    def test_placeholder_links_rejected(self):
        for bad in (
            "https://example.com/abc",
            "https://shopee.vn/YOUR_LINK_HERE",
            "https://affiliate.invalid/x",
            "not-a-url",
            "",
        ):
            product = Product.from_record(self.record(affiliate_url=bad))
            self.assertFalse(product.valid, bad)

    def test_unknown_domain_only_warns(self):
        product = Product.from_record(self.record(affiliate_url="https://shop.abc.vn/p/1"))
        self.assertTrue(product.valid)
        self.assertTrue(any("domain lạ" in w for w in product.warnings))

    def test_out_of_range_values_dropped(self):
        product = Product.from_record(self.record(rating="9", commission_rate="250%"))
        self.assertIsNone(product.rating)
        self.assertIsNone(product.commission_rate)
        self.assertEqual(len(product.warnings), 2)

    def test_missing_required_fields(self):
        product = Product.from_record({"product_id": "", "product_name": "", "affiliate_url": ""})
        self.assertFalse(product.valid)
        self.assertGreaterEqual(len(product.problems), 3)


if __name__ == "__main__":
    unittest.main()
