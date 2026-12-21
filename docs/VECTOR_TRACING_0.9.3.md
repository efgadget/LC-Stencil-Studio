# LC Stencil Studio 0.9.3-dev — vettorizzazione automatica

## Flusso operativo

1. Importare un'immagine, selezionarla e impostare misure e rotazione CAD.
2. Nella scheda **Stencil**, generare la maschera bianco e nero. Nero = area
   rimossa, bianco = materiale conservato. Se necessario, generare i ponticelli
   automatici dal menu Stencil prima di vettorizzare.
3. Aprire **Vettori** (scheda laterale, barra strumenti o menu Stencil) e
   selezionare **Genera tracciati**. I contorni chiusi saranno mostrati in rosso.
4. **Mostra solo i contorni** nasconde visivamente la maschera senza modificarla;
   disattivare per confrontare contorni e raster. Il pannello mostra numero di
   contorni, isole interne, vertici e contatti puntuali da verificare.
5. Le modifiche CAD (posizione, scala, rotazione) si applicano anche ai
   tracciati. Duplicare un elemento copia i tracciati indipendentemente.
   Qualsiasi nuova maschera o rigenerazione dei ponticelli invalida i tracciati
   precedenti: rigenerarli. Rimuovi tracciati lascia intatta la maschera.

## Algoritmo

Seguono il confine esatto, a livello dei bordi dei pixel, di ogni area nera.
Le polilinee chiuse includono contorni interni ed esterni; non ripetono gli
spigoli e rimuovono i punti intermedi esattamente allineati. I contorni
hanno orientamento opposto tra bordi esterni e fori. Non viene alterato
alcun pixel rispetto alla maschera. Le connessioni diagonali a larghezza
zero sono segnalate per la verifica; non equivalgono a ponticelli fisici.

Il calcolo avviene in background con controllo di identità e revisione della
maschera, per scartare risultati obsoleti o relativi a elementi rimossi.
Il file LCS v2 conserva una proprietà opzionale per ciascun elemento
(`stencil_preview.vector`, algoritmo 1 e modalità di visualizzazione).
I contorni sono rigenerati deterministicamente dalla maschera alla riapertura,
inclusi i ponticelli salvati. Non vengono ancora memorizzate modifiche manuali
ai nodi. Le vecchie versioni ignorano il campo e mostrano solo il raster;
conservare una copia di sicurezza.

## Limiti

- 2 milioni di pixel, 300.000 spigoli della maschera, 20.000 contorni.
  Maschere molto rumorose richiedono una pulizia preliminare.
- Vettori ortogonali esatti: non ancora curve Bézier o levigatura dei bordi.
- Non sono ancora implementati export SVG/DXF, editor nodi, ordine di taglio,
  compensazione del kerf, controllo meccanico dei ponticelli o invio al laser.
- Verificare sempre isole, contatti puntuali e dimensioni fisiche.
  Collaudo desktop Windows e lavorazioni reali ancora da svolgere.
