# LC Stencil Studio 0.9.1-dev – Progetti portatili e centratura

## Nuove funzioni
- Il rettangolo fisico del materiale è il riferimento di centratura e
  adattamento (non l'intera griglia né gli altri elementi).
- Adatta al materiale conserva la rotazione e scala proporzionalmente
  l'ingombro attuale, quindi lo centra. Adatta vista inquadra il materiale.
- Importa aggiunge un nuovo elemento. Duplica crea un'istanza indipendente,
  con sorgente, CAD e stato dell'anteprima propri. La lista Elementi consente
  di selezionare anche immagini sovrapposte.
- Tutti gli elementi, l'ordine di sovrapposizione, la selezione, posizione,
  dimensioni, rotazione e impostazioni stencil vengono salvati.
- Il formato LCS v2 incorpora i pixel originali come PNG senza perdita,
  codificati Base64. Il contenuto identico è memorizzato una sola volta
  (SHA-256); non dipende dalla presenza dei file originali.
- La cancellazione rimuove l'istanza; una risorsa non più usata non viene salvata.

## Compatibilità
I documenti LCS v1 (0.8.0 e precedente 0.9.0) sono leggibili e migrabili
se la sorgente originale esiste, o se viene individuata tramite la finestra
di selezione. Il primo salvataggio della migrazione chiede una destinazione.
Salvare in un nuovo file per mantenere l'originale: le versioni precedenti
non leggono il formato v2. Un file non valido o una sorgente mancante non
sostituiscono il progetto aperto.

## Limiti
Il formato include immagini originali in PNG, non i byte originali JPEG
o i metadati associati. Le anteprime stencil restano raster e al momento
sono limitate a 2 milioni di pixel; rigenerare i ponticelli dopo un cambio
dimensioni. Non equivale a vettorizzazione, livelli di taglio o file laser.
Il collaudo desktop Windows e la lavorazione fisica restano da effettuare.

## Test
`python -m unittest discover -s tests -v`.
