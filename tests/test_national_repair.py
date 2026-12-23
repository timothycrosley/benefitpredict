import unittest

from scripts.national_repair import remove_conflicts


class RepairTests(unittest.TestCase):
    def test_an_ambiguous_price_discards_the_item(self):
        price = (
            '"negotiated_type":"negotiated","Price":20,"expiration_date,":"2027",'
            '"setting":"both","service_code":null,"billing_class":"professional"'
        )
        data = (
            '{"last_updated_on":"2026-12-02","last_updated_on":"12/02/2026",'
            '"in_networks":[{"id":1},{"id":2,"negotiated_rates":{'
            + price
            + ","
            + price.replace(":20,", ":40,")
            + "}}]}"
        )
        doc, n = remove_conflicts(data)
        self.assertEqual(n, 1)
        self.assertEqual(doc["in_networks"], [{"id": 1}])
        self.assertEqual(doc["last_updated_on"], "2026-12-02")
        with self.assertRaises(ValueError):
            remove_conflicts(data.replace("12/02/2026", "12/01/2026"))

    def test_unreviewed_duplicate_fails_closed(self):
        with self.assertRaises(ValueError):
            remove_conflicts('{"in_networks":[{"id":1,"id":2}]}')

    def test_only_repair_moda_free_text(self):
        from scripts.national_repair import moda_encoding_error

        def error(field):
            body = b'"' + field + b'":"abc\x96"'
            return UnicodeDecodeError(
                "utf-8", body, len(body) - 2, len(body) - 1, "invalid byte"
            )

        self.assertEqual(moda_encoding_error(error(b"description"))[0], "–")
        with self.assertRaises(UnicodeDecodeError):
            moda_encoding_error(error(b"billing_code"))
