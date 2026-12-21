# LC Stencil Studio 0.9.5-dev — ponticelli avanzati

Apri **Stencil → Editor ponticelli avanzati** (anche nella barra strumenti
o dalla scheda Stencil). Si parte sempre dalla maschera bianco e nero
non alterata. Il disegno rimane intatto finché non premi Applica ponticelli.

- **Rigenera automatici** collega le regioni bianche raggiungibili dal
  bordo, scegliendo percorsi brevi orizzontali/verticali; puoi preferire
  una delle due direzioni. I ponticelli risultano individualmente modificabili.
- **Disegna orizzontale/verticale**: due clic sul materiale bianco,
  con il secondo allineato al primo. Oppure inserisci gli estremi X/Y
  in pixel e premi Aggiungi. La striscia deve attraversare almeno un
  pixel nero e restare interamente dentro l'immagine.
- **Seleziona/sposta**: clicca o scegli una striscia nell'elenco; trascinala
  oppure modifica gli estremi e la larghezza e premi Modifica selezionato.
- Annulla/Ripeti fino a 30 operazioni, elimina singolarmente o rimuovi tutti.
- Le regioni bianche scollegate dal perimetro sono colorate in arancione;
  il conteggio si aggiorna dopo ogni modifica. Il collegamento è valutato
  sui pixel a 4 vicini: i contatti solo diagonali non sono considerati collegati.

## Misure e persistenza

La larghezza in millimetri viene convertita in pixel arrotondando per
eccesso al pixel intero, con la scala CAD perpendicolare alla striscia;
funziona anche con scala X/Y non uniforme. Nel selettore è mostrato
lo spessore effettivo. Il ridimensionamento CAD scala anche i ponticelli:
riaprendo l'editor lo spessore in mm viene ricalcolato dalla nuova scala.
Per mantenere una larghezza fisica fissa dopo una scala, regolarla di nuovo.

LCS v2 conserva per elemento la ricetta `bridge.algorithm = 2` con
estremi e larghezza in pixel. Lo stesso raster viene rigenerato alla
riapertura; è vettorizzabile senza perdere i ponticelli.
Le anteprime automatiche precedenti rimangono leggibili; per modificarle
singolarmente, rigenerarle nell'editor. Versioni precedenti alla 0.9.5
non supportano i nuovi parametri: conservare un backup.

Le modifiche alla maschera sono bloccate mentre esistono ponticelli
avanzati; rimuoverli nell'editor per sbloccare i controlli raster.
Una nuova ricetta invalida i contorni automatici precedenti.
Per proteggere tracciati modificati manualmente, l'editor ponticelli è
bloccato finché tali tracciati non vengono rimossi o rigenerati esplicitamente.

## Limiti

Massimo 2 milioni di pixel e 500 ponticelli. La diagnosi è raster,
non una verifica meccanica: un collegamento può essere troppo sottile
per il materiale, oppure sparire a causa del kerf. Prima di esportare
e tagliare occorrono controllo delle larghezze e prova su materiale.
Non vengono generati ponticelli diagonali/curvi. Esportazione e collaudo
Windows/laser ancora da completare.
