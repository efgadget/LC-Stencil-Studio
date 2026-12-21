# LC Stencil Studio 0.9.4-dev — editor dei nodi

Dopo aver generato i tracciati, apri **Vettori → Modifica nodi**.
La finestra dedicata mostra i contorni rossi, il contorno attivo blu
e i suoi nodi selezionabili. La rotella ingrandisce/riduce la vista;
trascina lo spazio libero per spostare l'inquadratura.

- Seleziona un contorno e un nodo. Trascina il nodo oppure scrivi le
  coordinate X/Y locali in pixel sorgente (precisione 0,001 px).
- Inserisci un nodo nel punto medio del segmento successivo, oppure
  cancella il nodo selezionato. Restano almeno tre nodi per contorno.
- Smussa angoli (15%): sostituisce ogni vertice con due punti sui segmenti
  adiacenti; è una smussatura poligonale, non una curva Bézier.
- Annulla/Ripeti: fino a 30 operazioni nella sessione. Applica modifiche
  trasferisce i tracciati al CAD; Annulla/chiudi lascia l'elemento invariato.

Le coordinate locali seguono scala, posizione e rotazione CAD. I tracciati
manuali restano separati dalla maschera raster, vengono copiati in modo
indipendente con Duplica e salvati esplicitamente in LCS v2
(`stencil_preview.vector.edited_contours`, algoritmo 2). I progetti automatici precedenti
continuano a essere aperti. La 0.9.3-dev rifiuta i progetti con nodi manuali;
versioni ancora più vecchie potrebbero ignorare i tracciati. Non risalvare
con versioni precedenti; conservare una copia di sicurezza.

L'editor rifiuta nodi coincidenti, contorni degeneri, geometria fuori
immagine, incroci, sovrapposizioni e annidamenti con orientamento incoerente.
I contatti tra estremi di contorni sono ammessi e segnalati. L'editor
supporta fino a 8.000 nodi complessivi, con un limite di 2 milioni di verifiche
geometriche per non bloccare l'interfaccia nei casi patologici.

Per proteggere il lavoro, le regolazioni raster dell'elemento modificato
sono bloccate; Rimuovi tracciati o Genera tracciati richiedono conferma
prima di sostituire le modifiche manuali. Dopo la rigenerazione si possono
cambiare nuovamente le regolazioni.

Le verifiche sono geometriche, non fisiche: smussare o muovere nodi può
alterare larghezze dei ponticelli, dettagli e continuità del materiale.
Controllare visivamente e collaudare su campioni reali prima del taglio.
Export SVG/DXF, curve Bézier e compensazione kerf non sono ancora inclusi.
