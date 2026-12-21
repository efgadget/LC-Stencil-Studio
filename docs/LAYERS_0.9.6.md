# LC Stencil Studio 0.9.6-dev — livelli

Ogni elemento importato o duplicato è un livello indipendente.
La colonna sinistra mostra i livelli **dal fondo al primo piano**,
con il numero di posizione, il nome e gli stati nascosto/bloccato.
Il nome del file sorgente rimane consultabile nel tooltip.

- **Rinomina livello** o doppio clic sul livello: assegna un nome
  (fino a 128 caratteri). Il nome del file originale non cambia.
- **Nascondi/Mostra**: disattiva/ripristina la visibilità dell'intero
  livello, compresi maschera e contorni. Un livello nascosto resta
  selezionabile nella lista per poterlo riattivare.
- **Blocca/Sblocca**: un livello bloccato resta visibile e selezionabile per
  consultazione, ma non può essere traslato, ridimensionato, ruotato,
  duplicato, eliminato o modificato tramite raster, ponticelli e vettori.
  I livelli nascosti sono ugualmente non modificabili.
- **Indietro/Avanti** spostano il livello di una posizione; **In fondo/In cima**
  lo collocano all'estremo. Nome, visibilità, blocco e ordine possono essere
  cambiati anche su un livello bloccato. La struttura di ogni immagine
  e le sue modifiche rimangono inalterate.
- Duplica genera un nuovo livello visibile/sbloccato con nome “(copia)”,
  contenuto indipendente e sorgente incorporata deduplicata.

I calcoli in background sono protetti: l'interfaccia attende il
completamento prima di nascondere/bloccare un livello; una eventuale
modifica a livello di motore invalida le richieste obsolete.

## Salvataggio e compatibilità

LCS v2 conserva la proprietà opzionale `layer` per ogni elemento
(nome, visibilità, blocco) e l'ordine degli elementi nell'array.
Vengono salvati anche gli elementi nascosti e la selezione nella lista.
I vecchi progetti privi di `layer` vengono migrati automaticamente
con nome sorgente, visibili e sbloccati, mantenendo l'ordine originale.
Versioni precedenti possono ignorare la proprietà: conservare un backup
e non usare versioni vecchie per modificare progetti con livelli.

## Limiti

La gestione attuale è per singolo elemento grafico; non ancora gruppi,
sottolivelli o livelli di lavorazione laser con parametri potenza/velocità.
SVG/DXF e l'inclusione/esclusione dei livelli in esportazione sono lo
sviluppo successivo. Collaudo desktop Windows e lavorazioni reali ancora
da effettuare.
