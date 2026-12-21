# LC Stencil Studio 0.10.0-dev — portale e accesso Windows

Il portale è separato dall'editor PySide6: nessuna elaborazione delle immagini viene spostata nel browser. I file e le funzionalità grafiche esistenti rimangono nel desktop. Il flusso di accesso prende spunto da Service DTF, con schermate e identità visiva proprie.

## Ruoli e flussi

- Cliente: registrazione con nome, email e password, conferma via link monouso, login, recupero password, stato/scadenza licenza, download dell'installer se configurato e licenza attiva.
- Admin: login separato con username `admin`; elenco utenti, attivazione/rinnovo a data, revoca, sospensione/riattivazione e registro operazioni. La password iniziale proviene esclusivamente da una variabile segreta del server.
- Desktop: usa la medesima identità via API HTTPS, richiede licenza attiva (admin escluso dalla scadenza), usa token in memoria con durata massima di 8 ore; ricontrolla ogni 60 secondi. Se il controllo fallisce, blocca l'editor e richiede un nuovo accesso, lasciando intatto il progetto aperto e offrendo l'uscita standard con salvataggio.
- Le licenze iniziano in attesa di attivazione: l'admin decide la scadenza. Nessun acquisto o abbonamento automatico è stato introdotto.
- L'attivazione, revoca e cambio stato invalidano le sessioni precedenti del cliente; il reset password fa altrettanto. La scadenza opera fino a fine giornata in Europe/Rome.
- Il controllo desktop online è un controllo applicativo, non una protezione DRM contro la modifica del programma. La connessione è necessaria; eventuali indisponibilità del server richiedono un nuovo accesso.

## Componenti

| Componente | Responsabilità |
| --- | --- |
| `portal/app.py` | Flask, pagine server-rendered, autenticazione, gestione licenze, API, mail |
| `portal/templates/` + `portal/static/` | UI responsive cliente/admin |
| PostgreSQL | Schema separato `stencil_portal`: account, token hash, limiti richieste, audit |
| `src/account/` | Client HTTP e dialoghi Qt, controllo sessione |
| `src/main.py` | Login prima della creazione o apertura del progetto |

## Verifica locale

Installare le dipendenze in un ambiente virtuale:
```bash
python -m pip install -r requirements.txt -r portal/requirements.txt
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v
```

Per l'avvio di sviluppo impostare da shell `STENCIL_DEV=1` e una password di test segreta in `STENCIL_ADMIN_PASSWORD`, quindi:
```bash
python portal/app.py
```
Il portale locale è raggiungibile su http://localhost:5000. SQLite è solo per sviluppo o test. Il desktop usa `STENCIL_PORTAL_URL=http://localhost:5000` oppure l'indirizzo inserito nel dialogo. La registrazione reale richiede SMTP; i test usano un destinatario simulato, senza invii esterni.

## Configurazione produzione (Render + PostgreSQL/Supabase)

Creare un nuovo servizio dedicato, account efgadget, ramo di integrazione dopo il collaudo. Non utilizzare il database o i dati di altri gestionali. Root directory `portal`, runtime Python 3.11, build `pip install -r requirements.txt`, start `gunicorn wsgi:app --workers 1 --threads 4 --bind 0.0.0.0:$PORT`, health check `/health`.

Impostare nel servizio, non nel repository:
- `DATABASE_URL`: connessione dedicata PostgreSQL con TLS e permessi sul proprio schema (se Supabase, session pooler compatibile con SQLAlchemy/psycopg; non esporre lo schema applicativo all'API pubblica). Usare un ruolo dedicato proprietario dello schema privato stencil_portal, senza privilegi amministrativi sul progetto.
- `STENCIL_SECRET_KEY`: segreto casuale >= 32 caratteri, persistente.
- `STENCIL_ADMIN_PASSWORD`: password iniziale indicata dal proprietario, solo tramite segreto del servizio. Una volta creato l'admin, il suo hash è conservato nel DB; il riavvio non lo sostituisce.
- `STENCIL_PUBLIC_URL`: origine HTTPS effettiva di Render; in assenza della variabile viene usata `RENDER_EXTERNAL_URL` fornita da Render.
- `STENCIL_TRUST_PROXY=1` soltanto dietro il proxy Render affidabile.
- `BREVO_API_KEY` e `BREVO_SENDER`: API transazionale HTTPS di Brevo e indirizzo mittente verificato. Soluzione preferita su Render Free, che blocca le porte SMTP comuni. L'API ha precedenza su SMTP. Non salvare i segreti su GitHub.
- In alternativa, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`: mittente autorizzato per verifica email e recupero password (STARTTLS).
- `STENCIL_DOWNLOAD_URL`: link HTTPS all'installer pubblicato, quando pronto.
- Non attivare `STENCIL_DEV` in produzione.

Distribuzione desktop: configurare `STENCIL_PORTAL_URL` con l'origine HTTPS prima di confezionare la versione Windows. Gli utenti non devono cambiare l'indirizzo configurato.

## Prima della pubblicazione

- Provisioning del database persistente e verifica collegamento PostgreSQL reale; test attuali SQLite.
- Configurazione SMTP e verifica recapito/conferma/reset reali.
- Verificare su Windows il programma e costruire un installer firmato o almeno corredato da checksum.
- Definire condizioni licenza, informativa privacy, conservazione dati, backup e ripristino.
- Verificare accesso amministrativo, scadenze, login contemporanei, indisponibilità server e prova su dispositivo reale.
- Valutare protezioni aggiuntive per l'amministratore, ad esempio secondo fattore e credenziale dedicata; non riusare password tra servizi.
- Migrazioni DB versionate prima di successivi aggiornamenti dello schema.

## Certificato PostgreSQL Supabase
Per il session pooler del progetto, usare `sslmode=verify-full&sslrootcert=certs%2Fsupabase-prod-ca-2021.crt` nella variabile DATABASE_URL (root directory `portal`). Il certificato pubblico Supabase Root 2021 CA è distribuito dal fornitore su https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt; fingerprint SHA-256 `80:70:25:AD:50:D4:ED:21:9D:2C:9C:7D:29:9C:00:4F:82:4E:B0:0C:F7:F6:5A:FE:F6:07:D0:7B:72:E6:CA:FA`. Monitorare eventuale rotazione/aggiornamento della CA. Il certificato non contiene chiavi private.
