import hashlib, io, sys, types, unittest, zipfile
from unittest.mock import patch, MagicMock
from scripts.snapshot_v3 import inspect_stream, kaggle_stream
DATA=b'id,url,posting_date\n1,x,2026-01-01\n'
class Offline(unittest.TestCase):
    def test_same(self):
        self.assertEqual(inspect_stream(io.BytesIO(DATA))[1],hashlib.sha256(DATA).hexdigest())
    def test_changed(self):
        self.assertNotEqual(inspect_stream(io.BytesIO(DATA))[1],inspect_stream(io.BytesIO(DATA+b'\n'))[1])
    def test_bad_headers(self):
        for data in (b'',b'id,url\n',b'id,url,posting_date,id\n'):
            with self.assertRaises(ValueError):
                inspect_stream(io.BytesIO(data))
    def test_zip(self):
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr('nested/vehicles.csv',DATA)
        req=MagicMock()
        req.get.return_value.__enter__.return_value.iter_content.return_value=[archive.getvalue()]
        with patch.dict(sys.modules,requests=req), kaggle_stream('test/vehicles') as stream:
            self.assertEqual(inspect_stream(stream)[1],hashlib.sha256(DATA).hexdigest())
            self.assertEqual(stream.read(),DATA)
if __name__=='__main__':
    unittest.main()
