"""Desktop API client. Tokens live only in memory."""
import json
from urllib.parse import urlparse
from urllib.request import Request, HTTPRedirectHandler, build_opener
from urllib.error import HTTPError, URLError


class AccessError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def normalize_portal(value):
    try:
        parsed=urlparse(value.strip().rstrip("/"))
        _=parsed.port
    except ValueError:
        raise AccessError("Indirizzo portale non valido.") from None
    if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ("","/") or
            (parsed.scheme!="https" and not (parsed.scheme=="http" and parsed.hostname in ("localhost","127.0.0.1","::1")))):
        raise AccessError("Usa l'indirizzo HTTPS del portale (HTTP solo su localhost).")
    return parsed.geturl().rstrip("/")


class PortalClient:
    def __init__(self,url):
        self.url=normalize_portal(url)
        self.token=None
        self.name=""
        self.role=""
        self.expires=0
        self.opener=build_opener(NoRedirect())

    def _post(self,action,data=None,timeout=10):
        headers={"Content-Type":"application/json","Accept":"application/json"}
        if self.token:
            headers["Authorization"]="Bearer "+self.token
        req=Request(self.url+"/api/v1/editor/"+action,data=json.dumps(data or {}).encode(),
                    headers=headers,method="POST")
        try:
            with self.opener.open(req,timeout=timeout) as response:
                raw=response.read(32769)
                if len(raw)>32768:
                    raise AccessError("Risposta del portale non valida.")
                result=json.loads(raw)
                if not isinstance(result,dict):
                    raise AccessError("Risposta del portale non valida.")
                return result
        except HTTPError as exc:
            try:
                error=json.loads(exc.read(4096)).get("error")
            except (ValueError,AttributeError):
                error=None
            raise AccessError(error if isinstance(error,str) else "Accesso non disponibile. Riprova.") from None
        except (URLError,TimeoutError,OSError,ValueError):
            raise AccessError("Portale non raggiungibile. Verifica indirizzo e connessione.") from None

    def login(self,identity,password):
        result=self._post("login",{"identity":identity,"password":password},timeout=50)
        if not isinstance(result.get("token"),str) or not result["token"]:
            raise AccessError("Il portale non ha restituito una sessione valida.")
        self.token=result["token"]
        self.name=result.get("name","Utente")
        self.role=result.get("role","user")
        self.expires=result.get("expires",0)
        return self

    def check(self):
        if not self.token or not self._post("check").get("ok"):
            raise AccessError("Sessione non valida.")
        return True

    def logout(self):
        if self.token:
            try:
                self._post("logout",timeout=8)
            finally:
                self.token=None
