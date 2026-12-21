"""Portal lifecycle and permission regression tests (no external services)."""
import re
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from sqlalchemy import select
from werkzeug.security import check_password_hash
from portal.app import create_app, Account, Token

ADMIN = "TestOnly-Admin-457!"
USER = "TestOnly-User-913!"
EMAIL = "customer@example.test"

class PortalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.mail=[]
        self.app=create_app({
            "TESTING": True, "DATABASE_URL": "sqlite:///"+str(Path(self.temp.name)/"test.db"),
            "ADMIN_PASSWORD": ADMIN, "SECRET_KEY": "test-key-not-for-production",
            "PUBLIC_URL": "http://localhost:5000",
            "MAIL_SENDER": lambda *args: self.mail.append(args),
            "DOWNLOAD_URL": "https://example.test/installer.exe",
        })
        self.client=self.app.test_client()
        self.admin=self.app.test_client()

    def tearDown(self):
        self.app.extensions["stencil_db"].kw["bind"].dispose()
        self.temp.cleanup()

    def post(self, client, path, data):
        with client.session_transaction() as session:
            csrf=session["csrf"]
        return client.post(path,data=dict(data,csrf=csrf))

    def register(self, verify=True):
        self.assertEqual(self.client.get("/register").status_code,200)
        result=self.post(self.client,"/register",dict(name="Cliente",email=EMAIL,password=USER))
        self.assertEqual(result.status_code,302)
        self.assertEqual(len(self.mail),1)
        link=re.search(r"http://localhost:5000(\S+)",self.mail[0][2]).group(1)
        if verify:
            self.assertEqual(self.client.get(link).status_code,200)
            self.assertEqual(self.post(self.client,link,{}).status_code,302)
            self.assertEqual(self.client.get(link).status_code,400)
        return link

    def admin_login(self):
        self.admin.get("/admin/login")
        self.assertEqual(self.post(self.admin,"/admin/login",dict(identity="admin",password=ADMIN)).status_code,302)
        self.assertEqual(self.admin.get("/admin").status_code,200)
        self.assertIn(b"installer.exe", self.admin.get("/admin").data)

    def license_action(self,action):
        with self.app.extensions["stencil_db"]() as db:
            aid=db.scalar(select(Account.id).where(Account.identity==EMAIL))
        self.admin.get("/admin")
        result=self.post(self.admin,f"/admin/users/{aid}/license",{"action":action,"expiry":str(date.today()+timedelta(days=30))})
        self.assertEqual(result.status_code,302)

    def api_login(self,identity=EMAIL,password=USER):
        return self.client.post("/api/v1/editor/login",json=dict(identity=identity,password=password))

    def api_check(self,token,action="check"):
        return self.client.post("/api/v1/editor/"+action,json={},headers={"Authorization":"Bearer "+token})

    def test_branding_and_installable_manifest(self):
        for path in ("/login", "/admin/login"):
            page=self.client.get(path)
            self.assertEqual(page.status_code,200)
            for marker in (b'rel="manifest"',b'brand/apple-touch-icon.png',b'brand/icon-192.png',b'brand/favicon.ico'):
                self.assertIn(marker,page.data)
        response=self.client.get("/manifest.webmanifest")
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.mimetype,"application/manifest+json")
        import json,struct
        manifest=json.loads(response.data)
        self.assertEqual(manifest["start_url"],"/login")
        self.assertEqual(manifest["display"],"standalone")
        self.assertEqual(manifest["scope"],"/")
        for icon in manifest["icons"]:
            image=self.client.get(icon["src"])
            self.assertEqual(image.status_code,200)
            self.assertEqual(image.mimetype,"image/png")
            width,height=struct.unpack(">II",image.data[16:24])
            self.assertEqual(icon["sizes"],f"{width}x{height}")
        self.assertEqual(self.client.get("/favicon.ico").status_code,200)

    def test_registration_verification_licensing_and_revocation(self):
        link=self.register(verify=False)
        self.assertEqual(self.api_login().status_code,403)
        self.client.get(link)
        self.assertEqual(self.post(self.client,link,{}).status_code,302)
        self.assertEqual(self.api_login().status_code,403)
        self.client.get("/login")
        self.assertEqual(self.post(self.client,"/login",dict(identity=EMAIL,password=USER)).status_code,302)
        self.assertIn(b"In attesa",self.client.get("/area").data)
        self.assertEqual(self.client.get("/admin").status_code,403)
        self.admin_login()
        self.license_action("activate")
        self.client.get("/login")
        self.post(self.client,"/login",dict(identity=EMAIL,password=USER))
        self.assertIn(b"installer.exe",self.client.get("/area").data)
        token=self.api_login().json["token"]
        self.assertEqual(self.api_check(token).status_code,200)
        self.license_action("revoke")
        self.assertEqual(self.api_check(token).status_code,401)
        self.assertEqual(self.api_login().status_code,403)
        self.license_action("activate")
        token=self.api_login().json["token"]
        self.license_action("suspend")
        self.assertEqual(self.api_check(token).status_code,401)
        self.assertEqual(self.api_login().status_code,401)
        self.license_action("restore")
        self.assertEqual(self.api_login().status_code,200)

    def test_reset_revokes_existing_token(self):
        self.register()
        self.admin_login()
        self.license_action("activate")
        token=self.api_login().json["token"]
        self.client.get("/recover")
        self.assertEqual(self.post(self.client,"/recover",{"email":EMAIL}).status_code,302)
        link=re.search(r"http://localhost:5000(\S+)",self.mail[-1][2]).group(1)
        self.client.get(link)
        new="TestOnly-NewUser-773!"
        self.assertEqual(self.post(self.client,link,{"password":new}).status_code,302)
        self.assertEqual(self.client.get(link).status_code,400)
        self.assertEqual(self.api_check(token).status_code,401)
        self.assertEqual(self.api_login().status_code,401)
        self.assertEqual(self.api_login(password=new).status_code,200)

    def test_admin_separate_login_csrf_and_token_storage(self):
        self.assertEqual(self.client.get("/admin").status_code,302)
        self.assertEqual(self.client.post("/admin/login",data={"identity":"admin","password":ADMIN}).status_code,400)
        self.client.get("/login")
        r=self.post(self.client,"/login",dict(identity="admin",password=ADMIN))
        self.assertEqual(r.status_code,200)
        self.admin_login()
        token=self.api_login("admin",ADMIN).json["token"]
        with self.app.extensions["stencil_db"]() as db:
            a=db.scalar(select(Account).where(Account.identity=="admin"))
            self.assertNotEqual(a.password_hash,ADMIN)
            self.assertTrue(check_password_hash(a.password_hash,ADMIN))
            self.assertNotEqual(db.scalar(select(Token.digest)),token)
        self.assertEqual(self.api_check(token,"logout").status_code,200)
        self.assertEqual(self.api_check(token).status_code,401)

    def test_production_refuses_sqlite(self):
        with self.assertRaises(RuntimeError):
            create_app(dict(DEV=False, TESTING=False, DATABASE_URL="sqlite:///:memory:",SECRET_KEY="x"*40,PUBLIC_URL="https://example.test",ADMIN_PASSWORD=ADMIN))

if __name__=="__main__":
    unittest.main()
