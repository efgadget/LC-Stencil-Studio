# LC Stencil Studio 0.9.0-dev – Integrazione

Nota: documento storico del checkpoint iniziale. Per gli aggiornamenti su centratura e progetti portatili vedere [0.9.1-dev](PORTABLE_PROJECTS_0.9.1.md).

Questa versione riunisce `fix/0.8.0-hard-control` (CAD, salvataggio LCS)
e `feature/stencil-processing-0.7` (conversione binaria e anteprima ponticelli 0.7.2).
Il checkpoint `stable/0.8.0-checkpoint` rimane immutato.

## Funzioni riunite

- Nuovo/apri/salva progetto, importazione, selezione, trasformazioni CAD e rotazione.
- Menu Stencil: soglia 0–255, ripristino originale e anteprima ponticelli.
- Anteprime non distruttive, calcolate a partire dall'immagine originale.
- Calcolo dimensione ponticello secondo larghezza CAD dell'immagine principale;
  in caso di scala non uniforme, ripristinare le proporzioni prima di generare.
- Il formato LCS versione 1 resta compatibile in lettura con i file 0.8.0;
  il campo opzionale stencil_preview conserva soglia, modalità e parametri bridge.
- Il salvataggio mantiene le modifiche in memoria in caso di errore di scrittura.
- Una cancellazione dell'immagine principale azzera il suo stato di elaborazione.

## Limiti da affrontare successivamente

- Il bridge engine è un'anteprima raster, non un tracciato pronto per il laser.
  Controllare le isole non collegate e rigenerare dopo un cambio dimensioni.
  Massimo 2 milioni di pixel per le anteprime.
- Il documento continua a salvare una sola immagine. I duplicati sono solo
  temporanei; il salvataggio avverte esplicitamente prima di escluderli.
- Il riferimento al file immagine originale è ancora esterno.
- La centratura/adattamento al materiale, persistenza multi-elemento,
  vettorizzazione, livelli, registro, export e collaudo Windows restano da completare.

## Test

Avvio Windows dall'ambiente virtuale del progetto: `python src\main.py`.

Installazione dipendenze per test e avvio Qt: `python -m pip install PySide6`.

Test: `python -m unittest discover -s tests -v`.
Il test documentale funziona anche senza Qt; i test GUI richiedono PySide6.
I test GUI usano il backend Qt offscreen. Non equivalgono a un collaudo fisico Windows/laser.
