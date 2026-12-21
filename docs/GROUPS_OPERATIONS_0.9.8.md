# LC Stencil Studio 0.9.8-dev — gruppi e lavorazioni

Il pannello **Gruppi e lavorazioni** consente di assegnare uno o più elementi
a un gruppo, modificare il nome e i membri, e sciogliere il gruppo senza
cancellare elementi. Un elemento appartiene a un solo gruppo, senza gruppi
annidati. I gruppi sono associazioni logiche: non cambiano automaticamente
la sovrapposizione o la selezione CAD del singolo elemento.

Azioni collettive: mostra/nascondi, blocca/sblocca, sposta di X/Y millimetri,
centra sul materiale, porta tutti in cima o in fondo preservando l'ordine
relativo dei membri. Il movimento collettivo richiede tutti i membri visibili
e sbloccati; nascondere/bloccare attende qualsiasi elaborazione pendente
nel gruppo. L'appartenenza è modificabile in modo indipendente da blocco e
visibilità; duplicare un elemento conserva gruppo e lavorazione.

## Lavorazione di ogni elemento

- **Taglio**: tracciato rosso SVG, livello DXF ACI 1 (rosso).
- **Incisione lineare**: tracciato blu SVG, livello DXF ACI 5 (blu).
  Solo contorni vettoriali: non incisione raster o riempimento.
- **Riferimento**: visibile e modificabile sul piano di lavoro (salvo blocco),
  escluso completamente dall'esportazione anche se non vettorizzato.

Si esportano i soli elementi visibili di taglio/incisione con i relativi
tracciati già generati. Gli identificativi DXF includono lavorazione e
gruppo in forma ASCII, univoci per elemento. SVG aggiunge metadati
data-operation e data-group e conserva il singolo gruppo grafico per
elemento; non riordina gli elementi per gruppo. I colori sono marcatori
di lavorazione: **non** costituiscono comandi macchina, non impostano
potenza, velocità o modalità di taglio/incisione nel programma di controllo.
Verificare/reimpostare le lavorazioni in fase di importazione nel software
laser; kerf, sequenziamento, fusione contorni e inciso raster restano futuri.

## Compatibilità

I progetti precedenti vengono letti come taglio, senza gruppo. Metadati
non predefiniti sono memorizzati nei livelli LCS; documenti che li
contengono richiedono 0.9.8-dev o successive (le versioni con validazione
rigida 0.9.6/0.9.7 rifiutano i nuovi campi anziché ignorare i riferimenti).
Conservare il file precedente se si deve tornare a un vecchio programma.
Nessuna nuova dipendenza runtime.
