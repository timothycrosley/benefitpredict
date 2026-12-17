import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import r2_publish as r2


@patch.object(r2, "client")
class PublisherTests(unittest.TestCase):
    def setUp(self):
        Path("build").mkdir(exist_ok=True)
        directory = tempfile.TemporaryDirectory(dir="build")
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "sample.json"
        self.source.write_bytes(b'{"example":true}')

    def test_preview_is_offline(self, client):
        r2.publish(self.source, "v1", "WA/sample.json")
        client.assert_not_called()

    def test_create_only(self, client):
        r2.publish(self.source, "v1", "WA/sample.json", upload=True)
        put = client.return_value.put_object
        put.assert_called_once()
        params = put.call_args.kwargs
        self.assertEqual(params["Bucket"], "benefitpredict-data")
        self.assertEqual(params["Key"], "releases/v1/WA/sample.json")
        self.assertEqual(params["IfNoneMatch"], "*")
        self.assertEqual(params["Body"], self.source.read_bytes())

    def test_invalid_inputs(self, client):
        for name in ("../file.json", "/file.json", "raw.csv"):
            with self.assertRaises(ValueError):
                r2.publish(self.source, "v1", name, upload=True)
        self.source.write_bytes(b"[NaN]")
        with self.assertRaises(ValueError):
            r2.publish(self.source, "v1", "sample.json", upload=True)
        with self.assertRaises(ValueError):
            r2.publish(r2.CONFIG, "v1", "sample.json", upload=True)
        client.assert_not_called()
