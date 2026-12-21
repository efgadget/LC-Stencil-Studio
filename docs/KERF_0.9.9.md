# LC Stencil Studio 0.9.9-dev — compensazione kerf

File → Esporta tracciati → Compensazione kerf. Il valore esprime la larghezza
totale di taglio misurata sul materiale (non il raggio); 0 disattiva la
funzione. Impostazione da 0 a 5 mm con tre decimali come limite numerico
dell'applicazione, **non** come intervallo consigliato per una macchina.
Calcola l'anteprima, ingrandisci i dettagli e applica l'impostazione.

Si proteggono le regioni di materiale che devono rimanere nello stencil:
il percorso centrale è arretrato verso la regione nera rimossa di metà
del kerf. I contorni esterni si contraggono, le isole conservate si
espandono. Le coordinate sono fisiche, dopo scala e rotazione CAD.

- Solo livelli visibili di taglio, inclusi quelli bloccati, vengono
  compensati. Incisione lineare invariata, riferimenti esclusi.
- Calcolo GEOS/Shapely su poligoni con gerarchia di isole, anche annidate,
  e raccordi arrotondati. Non vengono sostituiti i contorni originali.
- Contatti, incroci, duplicati all'interno di un livello, sparizione o
  divisione di regioni, fusione di isole e risultati degeneri bloccano
  l'esportazione. Il controllo topologico non garantisce la conservazione
  di ogni dettaglio sottile o spigolo: verificare l'anteprima.
- I livelli restano indipendenti, non vengono uniti né rimossi i tagli
  duplicati fra livelli. La compensazione non ottimizza la sequenza.
- Anteprima: grigio tratteggiato originale, rosso compensato, blu incisione.
  Zoom e pan per ispezionare i dettagli. Modificare il valore invalida
  l'anteprima; occorre ricalcolarla. L'esportatore ricalcola sui contorni
  correnti, quindi blocca anche gli errori causati da modifiche successive.
- SVG e DXF esportano solo i tracciati finali, in mm. Metadato/commento
  documentano un kerf già applicato; **non applicarlo una seconda volta**
  nel software di lavorazione. Non sono presenti parametri macchina.

## Progetti e installazione

L'impostazione è salvata nel progetto. Con kerf attivo viene scritto
LCS v3, rifiutato dalle versioni precedenti del programma: si evita che
un vecchio esportatore ignori il kerf. Disattivandolo e salvando si torna
al formato v2 (con eventuali metadati gruppi/lavorazioni di 0.9.8).
I vecchi documenti vengono aperti a kerf zero.

Il motore richiede Shapely 2.1.2. Eseguire setup.bat per creare/aggiornare
la .venv e installare requirements.txt; poi run.bat. La dipendenza viene
caricata soltanto quando serve la compensazione. Se manca, il kerf
positivo è bloccato con una spiegazione; quello a zero continua a funzionare.

La verifica automatica della geometria non sostituisce la verifica delle
misure e del risultato su software e macchina laser reali.
