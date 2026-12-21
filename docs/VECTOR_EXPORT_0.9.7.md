# LC Stencil Studio 0.9.7-dev — esportazione SVG e DXF

File → Esporta tracciati → SVG oppure DXF. I file sono vettoriali: ogni anello
chiuso viene esportato come percorso senza riempimento o come LWPOLYLINE chiusa.
Non vengono inclusi immagini raster, griglia, selezione o bordo del materiale.

- Dimensioni reali in millimetri. SVG: dimensioni pagina e viewBox corrispondenti
  al materiale, origine in alto a sinistra. DXF ASCII R2000: INSUNITS=4,
  MEASUREMENT=1 e origine in basso a sinistra (asse Y invertito rispetto a SVG).
- Trasformazioni CAD effettive (posizione, scala anche non proporzionale,
  rotazione) applicate ai nodi. Zoom e selezione non incidono sul risultato.
- Tutti i livelli visibili, inclusi quelli bloccati, in ordine interno.
  Livelli nascosti esclusi. I nomi sono riportati nei gruppi SVG; nel DXF
  identificatori ASCII univoci per livello, con nome normalizzato.
- Si esportano soltanto i tracciati già generati e confermati, inclusi
  ponticelli tracciati e contorni modificati. I livelli visibili non vettorizzati,
  i tracciati fuori materiale, quelli degeneri e le elaborazioni pendenti
  bloccano l'operazione; nessun taglio viene omesso o troncato in silenzio.
- Un avviso richiede conferma per contatti puntuali e per più livelli:
  non viene effettuata alcuna fusione booleana o rimozione dei tagli duplicati.
- Scrittura atomica, nessuna modifica al progetto LCS o ai suoi stati.
  Nessuna nuova dipendenza necessaria in esecuzione.

L'esportazione non include compensazione del kerf, sequenziamento delle passate,
parametri macchina o controllo fisico delle isole. Prima di lavorare sul laser
importare il file, verificare scala 1:1, sovrapposizioni e ordine di taglio
nel software macchina. La compatibilità operativa su macchina reale e Windows
rimane da verificare.

## Precisione CAD e compatibilità

Qt espande il rettangolo di disegno di una frazione di pixel per il rendering.
Le misure CAD e dei ponticelli ora usano il rettangolo fisico dei pixel, non
quel margine di rendering. Le dimensioni interne salvate nel formato LCS
restano quelle del contratto precedente: riaprire un file esistente conserva
esattamente le trasformazioni, mentre il pannello mostra la misura fisica
corretta (che può essere leggermente diversa da quella indicata in 0.9.6).
