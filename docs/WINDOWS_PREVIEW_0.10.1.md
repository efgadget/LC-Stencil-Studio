# LC Stencil Studio 0.10.1-preview — distribuzione Windows

- Accesso all'editor preconfigurato su `https://stencil-studio-vp1k.onrender.com`.
  Nel binario confezionato il campo non è modificabile; la configurazione di sviluppo
  resta disponibile solo eseguendo il sorgente. Nessuna credenziale è incorporata.
- GitHub Actions esegue test Linux e Windows, crea l'app x64 con PyInstaller,
  effettua un avvio diagnostico, include le licenze delle dipendenze, crea ZIP
  portatile e installer NSIS per utente, verifica installazione e disinstallazione.
- La prerelease viene pubblicata solo dopo i test. L'installer non è firmato;
  confrontare SHA256SUMS.txt e installare solo da GitHub ufficiale.
- Per la distribuzione dal portale valorizzare `STENCIL_DOWNLOAD_URL` con il link
  HTTPS effettivo dell'asset dopo la verifica della release. Il download è mostrato
  all'amministratore e ai clienti con licenza attiva; il file GitHub è pubblico,
  ma l'editor richiede l'autenticazione e licenza online. Non sono previste licenze
  offline, DRM contro la modifica del sorgente o attivazioni automatiche a pagamento.
- L'installer rimuove solo i componenti dell'applicazione nei percorsi previsti;
  salvare i progetti `.lcs` nella cartella Documenti o in altra posizione personale.
- Da completare: firma del codice, prova sulla postazione Windows di produzione,
  test laser e configurazione del mittente Brevo per conferma e recupero email.
