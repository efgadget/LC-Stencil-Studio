"""Stencil Studio account portal. No credentials or production secrets in source."""
import os
import re
import hashlib
import hmac
import json
import secrets
import smtplib
import ssl
import time
from datetime import datetime, date, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo
from functools import wraps
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler

from flask import (Flask, request, session, redirect, url_for, render_template,
                   flash, jsonify, g, abort)
from sqlalchemy import (create_engine, MetaData, String, Integer, Boolean, Text,
                        ForeignKey, select, update, delete, func, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix

SCHEMA = "stencil_portal"
ITALY = ZoneInfo("Europe/Rome")
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
EDITOR_SECONDS = 8 * 60 * 60


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    identity: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(16), default="user")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    license_until: Mapped[int | None] = mapped_column(Integer, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created: Mapped[int] = mapped_column(Integer)


class Token(Base):
    __tablename__ = "tokens"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.accounts.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(16))
    expires: Mapped[int] = mapped_column(Integer, index=True)
    version: Mapped[int] = mapped_column(Integer)


class Rate(Base):
    __tablename__ = "rates"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window: Mapped[int] = mapped_column(Integer)
    count: Mapped[int] = mapped_column(Integer)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    action: Mapped[str] = mapped_column(String(48))
    target: Mapped[str] = mapped_column(String(254))
    at: Mapped[int] = mapped_column(Integer)


def now():
    return int(time.time())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def uid():
    return secrets.token_hex(16)


def iso_date(value):
    return datetime.fromtimestamp(value,ITALY).strftime("%d/%m/%Y") if value else "—"


def access_state(account):
    if account.suspended:
        return "Sospeso"
    if account.role == "admin":
        return "Amministratore"
    if not account.confirmed:
        return "Email da confermare"
    if account.license_until and account.license_until > now():
        return "Attiva"
    return "Scaduta" if account.license_until else "In attesa di attivazione"


def editor_allowed(account):
    return bool(account and access_state(account) in ("Attiva","Amministratore"))


class _NoMailRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def send_brevo(api_key, sender, address, subject, content):
    """Send via HTTPS for hosts that block SMTP; never log tokens or message bodies."""
    body=json.dumps({
        "sender":{"name":"Stencil Studio","email":sender},
        "to":[{"email":address}],
        "subject":subject,"textContent":content,
    }).encode("utf-8")
    request=Request("https://api.brevo.com/v3/smtp/email",data=body,method="POST",
                    headers={"api-key":api_key,"Content-Type":"application/json","Accept":"application/json"})
    with build_opener(_NoMailRedirect()).open(request,timeout=12) as result:
        if result.status!=201:
            raise OSError("Email delivery was not accepted")

def create_app(config=None):
    app=Flask(__name__)
    app.config.from_mapping(
        DEV=os.getenv("STENCIL_DEV")=="1",
        SECRET_KEY=os.getenv("STENCIL_SECRET_KEY"),
        DATABASE_URL=os.getenv("DATABASE_URL"),
        ADMIN_PASSWORD=os.getenv("STENCIL_ADMIN_PASSWORD"),
        PUBLIC_URL=os.getenv("STENCIL_PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL",""),
        SMTP_HOST=os.getenv("SMTP_HOST",""),
        SMTP_PORT=int(os.getenv("SMTP_PORT","587")),
        SMTP_USER=os.getenv("SMTP_USER",""),
        SMTP_PASSWORD=os.getenv("SMTP_PASSWORD",""),
        SMTP_FROM=os.getenv("SMTP_FROM",""),
        BREVO_API_KEY=os.getenv("BREVO_API_KEY",""),
        BREVO_SENDER=os.getenv("BREVO_SENDER",""),
        DOWNLOAD_URL=os.getenv("STENCIL_DOWNLOAD_URL",""),
        TRUST_PROXY=os.getenv("STENCIL_TRUST_PROXY")=="1",
        MAX_CONTENT_LENGTH=64*1024,
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    )
    if config:
        app.config.update(config)
    dev=app.config["DEV"] or app.testing
    if not dev:
        if not app.config["SECRET_KEY"] or len(app.config["SECRET_KEY"])<32:
            raise RuntimeError("Configure STENCIL_SECRET_KEY (minimum 32 characters)")
        public=urlparse(app.config["PUBLIC_URL"])
        if not app.config["DATABASE_URL"] or public.scheme!="https" or not public.hostname or public.username or public.password or public.query or public.fragment or public.path not in ("","/"):
            raise RuntimeError("Production requires PostgreSQL DATABASE_URL and HTTPS STENCIL_PUBLIC_URL")
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"]=secrets.token_urlsafe(48)
    app.config["SESSION_COOKIE_SECURE"]=not dev
    if app.config["TRUST_PROXY"]:
        app.wsgi_app=ProxyFix(app.wsgi_app,x_for=1,x_proto=1)
    url=app.config["DATABASE_URL"] or "sqlite:///stencil-dev.db"
    if url.startswith("postgres://"):
        url=url.replace("postgres://","postgresql+psycopg://",1)
    elif url.startswith("postgresql://"):
        url=url.replace("postgresql://","postgresql+psycopg://",1)
    engine=create_engine(url,pool_pre_ping=True)
    if engine.dialect.name=="sqlite":
        if not dev:
            raise RuntimeError("SQLite is development-only; use persistent PostgreSQL")
        engine=engine.execution_options(schema_translate_map={SCHEMA:None})
    elif engine.dialect.name=="postgresql":
        with engine.begin() as conn:
            # Provisioned production roles need only privileges in the private schema.
            exists=conn.scalar(text("SELECT 1 FROM pg_namespace WHERE nspname=:schema"),{"schema":SCHEMA})
            if not exists:
                conn.execute(text("CREATE SCHEMA IF NOT EXISTS stencil_portal"))
    else:
        raise RuntimeError("Unsupported database")
    Base.metadata.create_all(engine)
    maker=sessionmaker(bind=engine,expire_on_commit=False)
    app.extensions["stencil_db"]=maker
    # Bootstrap admin only from environment; NEVER hard-code or log the password.
    with maker.begin() as db:
        admin=db.scalar(select(Account).where(Account.identity=="admin"))
        if admin is None:
            password=app.config["ADMIN_PASSWORD"]
            if not password or len(password)<8:
                raise RuntimeError("Set STENCIL_ADMIN_PASSWORD before first startup")
            db.add(Account(id=uid(),identity="admin",name="Fabrizio",role="admin",
                           password_hash=generate_password_hash(password),confirmed=True,created=now()))
    # Do not keep the bootstrap plaintext in the application configuration.
    app.config["ADMIN_PASSWORD"]=None
    dummy_hash=generate_password_hash(secrets.token_urlsafe(32))

    def csrf():
        if "csrf" not in session:
            session["csrf"]=secrets.token_urlsafe(32)
        return session["csrf"]

    def audit(action,target):
        g.db.add(Audit(id=uid(),action=action,target=target,at=now()))

    @app.before_request
    def load_request():
        g.db=maker()
        g.account=None
        if session.get("uid"):
            account=g.db.get(Account,session["uid"])
            if account and not account.suspended and account.version==session.get("version"):
                g.account=account
            else:
                session.clear()
        if request.method=="POST" and not request.path.startswith("/api/v1/editor/"):
            supplied=request.form.get("csrf","")
            if not session.get("csrf") or not hmac.compare_digest(supplied,session["csrf"]):
                abort(400)

    @app.teardown_request
    def cleanup(error):
        db=g.pop("db",None)
        if db is not None:
            db.close()

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self'; img-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        if request.path!="/health":
            response.headers["Cache-Control"]="no-store"
        return response

    app.jinja_env.globals.update(csrf=csrf,access_state=access_state,iso_date=iso_date)
    app.jinja_env.globals["current_account"]=lambda:g.account

    def protected(role=None):
        def decorator(fn):
            @wraps(fn)
            def wrapper(*args,**kwargs):
                if not g.account:
                    return redirect(url_for("admin_login" if role=="admin" else "login"))
                if role and g.account.role!=role:
                    abort(403)
                return fn(*args,**kwargs)
            return wrapper
        return decorator

    def throttle(scope, identity="",limit=8,seconds=900):
        # Fixed time window, atomic upsert on both supported production/test DBs.
        key=digest(scope+"|"+identity)
        window=now()//seconds
        dialect=engine.dialect.name
        if dialect=="sqlite":
            from sqlalchemy.dialects.sqlite import insert
        else:
            from sqlalchemy.dialects.postgresql import insert
        from sqlalchemy import case
        with maker.begin() as db:
            stmt=insert(Rate).values(key=key,window=window,count=1)
            stmt=stmt.on_conflict_do_update(index_elements=[Rate.key],set_={
                "window":window,"count":case((Rate.window==window,Rate.count+1),else_=1)})
            count=db.scalar(stmt.returning(Rate.count))
        return count<=limit

    def credential_check(identity,password,admin=None):
        identity=identity.strip().lower()[:254]
        ip=request.remote_addr or "unknown"
        if not throttle("auth-ip",ip,limit=40) or not throttle("auth-id",identity,limit=10):
            return None,"Troppi tentativi. Riprova tra qualche minuto.",429
        account=g.db.scalar(select(Account).where(Account.identity==identity))
        valid=check_password_hash(account.password_hash if account else dummy_hash,password[:512])
        if not account or not valid or not password or len(password)>512 or (admin is not None and (account.role=="admin")!=admin) or account.suspended:
            return None,"Credenziali non valide o accesso sospeso.",401
        if not account.confirmed:
            return None,"Conferma prima il tuo indirizzo email.",403
        return account,"",200

    def browser_login(admin=False):
        if request.method=="POST":
            account,error,_=credential_check(request.form.get("identity",""),request.form.get("password",""),admin)
            if account:
                session.clear()
                session["uid"],session["version"]=account.id,account.version
                session.permanent=True
                return redirect(url_for("admin_dashboard" if admin else "dashboard"))
            flash(error,"error")
        return render_template("login.html",admin=admin)

    @app.get("/manifest.webmanifest")
    def web_manifest():
        response=app.send_static_file("manifest.webmanifest")
        response.mimetype="application/manifest+json"
        return response

    @app.get("/favicon.ico")
    def favicon():
        return app.send_static_file("brand/favicon.ico")

    @app.get("/health")
    def health():
        g.db.execute(text("SELECT 1"))
        return {"ok":True}

    @app.route("/",methods=["GET","POST"])
    @app.route("/login",methods=["GET","POST"])
    def login():
        return browser_login()

    @app.route("/admin/login",methods=["GET","POST"])
    def admin_login():
        return browser_login(True)

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    def mail_ready():
        return bool(app.config.get("MAIL_SENDER") or (app.config["BREVO_API_KEY"] and app.config["BREVO_SENDER"]) or (app.config["SMTP_HOST"] and app.config["SMTP_FROM"]))

    def send_mail(address,subject,content):
        if app.config.get("MAIL_SENDER"):
            app.config["MAIL_SENDER"](address,subject,content)
            return
        if app.config["BREVO_API_KEY"] and app.config["BREVO_SENDER"]:
            send_brevo(app.config["BREVO_API_KEY"],app.config["BREVO_SENDER"],address,subject,content)
            return
        msg=EmailMessage()
        msg["From"]=app.config["SMTP_FROM"]
        msg["To"]=address
        msg["Subject"]=subject
        msg.set_content(content)
        with smtplib.SMTP(app.config["SMTP_HOST"],app.config["SMTP_PORT"],timeout=12) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if app.config["SMTP_USER"]:
                smtp.login(app.config["SMTP_USER"],app.config["SMTP_PASSWORD"])
            smtp.send_message(msg)

    def issue(account,purpose,ttl):
        secret=secrets.token_urlsafe(32)
        g.db.execute(delete(Token).where(Token.account_id==account.id,Token.purpose==purpose)) if purpose!="editor" else None
        g.db.add(Token(digest=digest(secret),account_id=account.id,purpose=purpose,
                       expires=now()+ttl,version=account.version))
        return secret

    def email_link(account,purpose,endpoint,ttl):
        secret=issue(account,purpose,ttl)
        address=app.config["PUBLIC_URL"].rstrip("/") or "http://localhost:5000"
        link=address+url_for(endpoint,token=secret)
        subject="Conferma email - Stencil Studio" if purpose=="verify" else "Ripristino password - Stencil Studio"
        send_mail(account.identity,subject,subject+"\n\n"+link+"\n\nSe non hai richiesto questa operazione, ignora il messaggio.")
    
    def valid_email(value):
        return len(value)<=254 and bool(EMAIL.fullmatch(value))

    @app.route("/register",methods=["GET","POST"])
    def register():
        if request.method=="POST":
            name=request.form.get("name","").strip()
            email=request.form.get("email","").strip().lower()
            password=request.form.get("password","")
            if not throttle("register",request.remote_addr or "unknown",limit=8):
                flash("Troppi tentativi. Riprova più tardi.","error")
            elif not mail_ready():
                flash("Registrazione temporaneamente non disponibile: servizio email non configurato.","error")
            elif not name or len(name)>120 or not valid_email(email) or not 10<=len(password)<=128:
                flash("Inserisci nome, email valida e password di almeno 10 caratteri.","error")
            else:
                try:
                    account=g.db.scalar(select(Account).where(Account.identity==email))
                    if account is None:
                        account=Account(id=uid(),identity=email,name=name,password_hash=generate_password_hash(password),role="user",created=now())
                        g.db.add(account)
                        g.db.flush()
                        email_link(account,"verify","verify_email",24*3600)
                        audit("registered",email)
                        g.db.commit()
                    flash("Se l'email è disponibile, riceverai un messaggio di conferma.","success")
                    return redirect(url_for("login"))
                except IntegrityError:
                    g.db.rollback()
                    flash("Se l'email è disponibile, riceverai un messaggio di conferma.","success")
                    return redirect(url_for("login"))
                except (OSError,smtplib.SMTPException):
                    g.db.rollback()
                    flash("Invio email non riuscito. Riprova più tardi.","error")
        return render_template("register.html")

    @app.route("/recover",methods=["GET","POST"])
    @app.route("/resend",methods=["GET","POST"])
    def recover():
        resend=request.path=="/resend"
        if request.method=="POST":
            identity=request.form.get("email","").strip().lower()[:254]
            if mail_ready() and throttle("recovery-ip",request.remote_addr or "unknown",limit=10) and throttle("recovery-id",identity,limit=3):
                account=g.db.scalar(select(Account).where(Account.identity==identity,Account.role=="user"))
                if account and not account.suspended and (not account.confirmed if resend else account.confirmed):
                    try:
                        email_link(account,"verify" if resend else "reset","verify_email" if resend else "reset_password",24*3600 if resend else 1800)
                        g.db.commit()
                    except (OSError,smtplib.SMTPException):
                        g.db.rollback()
            flash("Se l'account è idoneo, riceverai un messaggio via email.","success")
            return redirect(url_for("login"))
        return render_template("recover.html",resend=resend)

    def token_account(secret,purpose):
        if not secret or len(secret)>128:
            return None,None
        token=g.db.get(Token,digest(secret))
        account=g.db.get(Account,token.account_id) if token else None
        if not token or token.purpose!=purpose or token.expires<=now() or not account or account.suspended or token.version!=account.version:
            return None,None
        return token,account

    def consume(token):
        result=g.db.execute(delete(Token).where(Token.digest==token.digest,Token.expires>now()))
        return result.rowcount==1

    @app.route("/verify/<token>",methods=["GET","POST"])
    def verify_email(token):
        item,account=token_account(token,"verify")
        if not item:
            return render_template("message.html",message="Link non valido o scaduto."),400
        if request.method=="POST":
            if not consume(item):
                abort(400)
            account.confirmed=True
            audit("confirmed",account.identity)
            g.db.commit()
            flash("Email confermata. Puoi accedere.","success")
            return redirect(url_for("login"))
        return render_template("confirm.html",reset=False)

    @app.route("/reset/<token>",methods=["GET","POST"])
    def reset_password(token):
        item,account=token_account(token,"reset")
        if not item:
            return render_template("message.html",message="Link non valido o scaduto."),400
        if request.method=="POST":
            password=request.form.get("password","")
            if not 10<=len(password)<=128:
                flash("La password deve avere almeno 10 caratteri.","error")
            else:
                if not consume(item):
                    abort(400)
                account.password_hash=generate_password_hash(password)
                account.version+=1
                g.db.execute(delete(Token).where(Token.account_id==account.id))
                audit("password_reset",account.identity)
                g.db.commit()
                session.clear()
                flash("Password aggiornata.","success")
                return redirect(url_for("login"))
        return render_template("confirm.html",reset=True)

    def editor_download_url():
        url=app.config["DOWNLOAD_URL"]
        return url if url.startswith("https://") else ""

    @app.get("/area")
    @protected("user")
    def dashboard():
        return render_template("dashboard.html",account=g.account,download=editor_download_url(),
                               allowed=editor_allowed(g.account))

    @app.get("/admin")
    @protected("admin")
    def admin_dashboard():
        users=list(g.db.scalars(select(Account).where(Account.role=="user").order_by(Account.created.desc())))
        events=list(g.db.scalars(select(Audit).order_by(Audit.at.desc()).limit(30)))
        return render_template("admin.html",users=users,events=events,download=editor_download_url(),
                               active=sum(editor_allowed(a) for a in users),
                               pending=sum(not a.confirmed for a in users))

    @app.post("/admin/users/<account_id>/license")
    @protected("admin")
    def license_action(account_id):
        account=g.db.get(Account,account_id)
        if not account or account.role!="user":
            abort(404)
        action=request.form.get("action")
        if action=="activate":
            try:
                expiry=date.fromisoformat(request.form.get("expiry",""))
                until=int(datetime.combine(expiry+timedelta(days=1),datetime.min.time(),ITALY).timestamp())
                if until<=now() or until>2147483647:
                    raise ValueError()
            except (ValueError,OverflowError):
                flash("Seleziona una data di scadenza valida.","error")
                return redirect(url_for("admin_dashboard"))
            if not account.confirmed or account.suspended:
                flash("Conferma email e account non sospeso sono necessari.","error")
                return redirect(url_for("admin_dashboard"))
            account.license_until=until
        elif action=="revoke":
            account.license_until=None
        elif action=="suspend":
            account.suspended=True
        elif action=="restore":
            account.suspended=False
        else:
            abort(400)
        account.version+=1
        g.db.execute(delete(Token).where(Token.account_id==account.id))
        audit(action,account.identity)
        g.db.commit()
        flash("Account aggiornato.","success")
        return redirect(url_for("admin_dashboard"))

    @app.post("/api/v1/editor/login")
    def editor_login():
        data=request.get_json(silent=True) or {}
        if not isinstance(data,dict) or not all(isinstance(data.get(k),str) for k in ("identity","password")):
            return jsonify(error="Richiesta non valida"),400
        account,error,status=credential_check(data["identity"],data["password"])
        if not account:
            return jsonify(error=error),status
        if not editor_allowed(account):
            return jsonify(error="Licenza non attiva. Accedi al portale per verificare lo stato."),403
        token=issue(account,"editor",EDITOR_SECONDS)
        g.db.execute(delete(Token).where(Token.expires<=now()))
        g.db.commit()
        return jsonify(token=token,name=account.name,role=account.role,expires=now()+EDITOR_SECONDS)

    def editor_token():
        header=request.headers.get("Authorization","")
        return token_account(header[7:] if header.startswith("Bearer ") else "","editor")

    @app.post("/api/v1/editor/check")
    def editor_check():
        token,account=editor_token()
        if not token or not editor_allowed(account):
            return jsonify(error="Sessione o licenza non valida."),401
        return jsonify(ok=True,name=account.name)

    @app.post("/api/v1/editor/logout")
    def editor_logout():
        token,_=editor_token()
        if token:
            consume(token)
            g.db.commit()
        return jsonify(ok=True)

    return app


if __name__=="__main__":
    create_app().run(host="127.0.0.1",port=5000)
