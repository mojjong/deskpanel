import json, hashlib, base64, sys, unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from urllib.parse import parse_qs, urlsplit
from deskpanel.studio.tray import app_pair_link
import deskpanel.windows.update as updater
from deskpanel.windows.update import verify_manifest, payload, select_release, version, allowed_url

class UpdateTests(unittest.TestCase):
    def test_app_qr(self):
        url="http://100.80.10.2:8765/#pair=AB12CD34"
        link=urlsplit(app_pair_link(url))
        self.assertEqual((link.scheme,link.netloc),("deskpanel","pair"))
        self.assertEqual(parse_qs(link.query),{"url":[url]})
        for web in ("http://pc:8765/","http://pc:8765/#token=legacy"):
            self.assertEqual(app_pair_link(web),web)

    def test_signature(self):
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"temporary test")])
        now=datetime.now(timezone.utc)
        cert=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(now).not_valid_after(now+timedelta(days=1)).sign(key,hashes.SHA256())
        der=cert.public_bytes(serialization.Encoding.DER)
        pin=hashlib.sha256(der).hexdigest()
        m={"version":"v0.5.0-beta.7","name":"DeskPanelStudio.exe","size":123,"sha256":"a"*64}
        e={"manifest":m,"certificate":base64.b64encode(der).decode(),"signature":base64.b64encode(key.sign(payload(m),padding.PKCS1v15(),hashes.SHA256())).decode()}
        self.assertEqual(verify_manifest(e,pin),m)
        with self.assertRaises(Exception): verify_manifest(e,"b"*64)
        m["sha256"]="c"*64
        with self.assertRaises(Exception): verify_manifest(e,pin)
    def test_metadata_only(self):
        major,minor,patch_no,beta=version(updater.VERSION)
        tag=f"v{major}.{minor}.{patch_no+1}-beta.1"
        root=f"https://github.com/mojjong/deskpanel/releases/download/{tag}/"
        rel={"tag_name":tag,"assets":[{"name":n,"state":"uploaded","browser_download_url":root+n} for n in ("DeskPanelStudio.exe","DeskPanelStudio.update.json")]}
        manifest={"version":tag,"name":"DeskPanelStudio.exe","size":123,"sha256":"a"*64}
        envelope={"manifest":manifest}
        with patch.object(updater,"SIGNER_SHA256","test"),patch.object(updater,"read_json",side_effect=[[rel],envelope]) as read,patch.object(updater,"verify_manifest",return_value=manifest),patch.object(updater,"open_url") as download:
            self.assertEqual(updater.available_update(),(tag,root,envelope))
            self.assertEqual(read.call_count,2)
            download.assert_not_called()

    def test_version_and_asset_allowlist(self):
        self.assertGreater(version("v0.5.0-beta.10"),version("0.5.0-beta.9"))
        root="https://github.com/mojjong/deskpanel/releases/download/v0.5.0-beta.7/"
        r={"tag_name":"v0.5.0-beta.7","assets":[{"name":n,"state":"uploaded","browser_download_url":root+n} for n in ("DeskPanelStudio.exe","DeskPanelStudio.update.json")]}
        self.assertEqual(select_release([r],"0.5.0-beta.6")[1],"v0.5.0-beta.7")
        r["assets"][0]["browser_download_url"]="https://example.com/DeskPanelStudio.exe"
        self.assertIsNone(select_release([r],"0.5.0-beta.6"))
        self.assertFalse(allowed_url("http://github.com/"))
        self.assertFalse(allowed_url("https://github.com.evil.test/"))
        self.assertTrue(allowed_url("https://release-assets.githubusercontent.com/"))
if __name__=="__main__": unittest.main()
