"""Offline quick start for the complete stencil workflow."""

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTextBrowser, QVBoxLayout


_GUIDE = """
<h2>1. Crea il progetto e importa l'immagine</h2>
<p><b>File → Nuovo Progetto</b> (Ctrl+N): assegna un nome e scegli il formato del materiale.
Premi <b>Crea Progetto</b>. Puoi cambiare il formato anche dopo: <b>Materiali → Imposta materiale</b>, scegli un preset o inserisci larghezza, altezza e spessore. Il disegno non viene ridimensionato. Dalla toolbar premi <b>Importa</b> e scegli un file PNG, JPG, JPEG o BMP.
Per iniziare usa un'immagine semplice, ad esempio una lettera O nera su fondo bianco.</p>
<h2>2. Imposta dimensioni e posizione (CAD)</h2>
<p>Seleziona l'immagine sul foglio o nell'elenco Livelli. Nella scheda <b>CAD</b>, imposta larghezza e altezza in mm, posizione X/Y e rotazione. Lascia attivo <b>Mantieni proporzioni</b> per non deformare l'immagine. Premi <b>APPLICA MISURE</b>, quindi <b>Centra</b> oppure <b>Adatta materiale</b> se necessario. Verifica che il disegno sia interamente nel foglio.</p>
<h2>3. Crea la maschera in bianco e nero</h2>
<p>Premi <b>Stencil</b> sulla toolbar. Regola soglia, luminosità e contrasto fino a ottenere bordi nitidi.
<b>Nero = materiale da rimuovere; bianco = materiale da conservare.</b>
Usa <b>Inverti positivo / negativo</b> se il risultato è rovesciato. Se il fondo è uniforme, prova a rimuoverlo; usa Area min. ritagli / fori con moderazione per pulire i piccoli dettagli.
Premi <b>GENERA ANTEPRIMA</b> e attendi il risultato.</p>
<h2>4. Aggiungi i ponticelli</h2>
<p>Premi <b>Ponticelli</b> sulla toolbar. Imposta la larghezza dei collegamenti in mm, quindi <b>Rigenera automatici</b>. Le isole bianche scollegate sono evidenziate in arancione. Aggiungi o modifica i collegamenti se necessario: il centro di lettere come A, O e R deve restare unito al resto del materiale.
Controlla che non vi siano isole scollegate e che i ponticelli siano robusti per il materiale scelto. Premi <b>Applica ponticelli</b>.</p>
<h2>5. Genera i tracciati vettoriali</h2>
<p>Apri <b>Vettori</b> e premi <b>GENERA TRACCIATI</b>. I contorni chiusi vengono visualizzati sopra la maschera; controlla la forma e gli eventuali avvisi. Con <b>MODIFICA NODI</b> puoi correggere i contorni quando necessario. Se modifichi la maschera o i ponticelli, rigenera i tracciati. Ripeti per ogni livello visibile da esportare e verifica che la lavorazione sia <b>Taglio</b>, non Riferimento.</p>
<h2>6. Salva il progetto ed esporta</h2>
<p>Salva con <b>File → Salva</b> (Ctrl+S) nel formato .lcs, per poter riprendere il lavoro. Se hai misurato la larghezza di taglio (kerf) sul materiale, apri <b>File → Esporta tracciati → Compensazione kerf</b>, calcola e controlla l'anteprima; altrimenti lascia il valore a zero.
Premi <b>Verifica file laser</b> sulla toolbar. Per uno stencil scegli foglio unico, imposta margine e dettaglio minimo verificati sul materiale, conferma la compatibilità e premi Calcola verifica. Per pezzi separati usa Ritaglio generico (non controlla le isole). Correggi tutti gli errori. Vai in <b>File → Esporta tracciati → SVG (.svg)</b> o <b>DXF (.dxf)</b>: la verifica obbligatoria viene ripetuta prima della scelta del file. I tracciati sono in millimetri.</p>
<h2>7. Controlla il file nel software laser</h2>
<p>Importa l'SVG o il DXF in LightBurn o nel software della tua macchina. Controlla la scala 1:1, i contorni chiusi, il margine del materiale, i ponticelli e i tagli sovrapposti; non applicare due volte la compensazione kerf. Stencil Studio non invia il lavoro alla macchina né imposta i parametri di taglio: segui le istruzioni del produttore e fai una prova su un materiale compatibile.</p>
<p style="background-color:#fff1df; color:#733c12; padding:9px;"><b>Sicurezza:</b> un materiale presente nell'elenco CAD non è automaticamente adatto al laser. Non tagliare PVC, vinile o materiali di composizione sconosciuta. Usa solo materiali autorizzati dal produttore della macchina, con aspirazione e protezioni adeguate.</p>
<h2>Se qualcosa non funziona</h2>
<ul><li>Anteprima non disponibile? Seleziona un'immagine visibile e sbloccata e genera l'anteprima.</li>
<li>Esportazione bloccata? Attendi l'elaborazione, genera i vettori di ogni livello visibile da esportare e riporta i tracciati entro il materiale.</li>
<li>Maschera bloccata? Rimuovi i tracciati modificati e/o i ponticelli avanzati prima di cambiare l'elaborazione; rigenerali dopo la modifica.</li></ul>
"""


class HelpDialog(QDialog):
    """Readable, scrollable guide; no network and no edits to the project."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Aiuto — Guida rapida Stencil Studio")
        self.resize(800, 660)
        self.setMinimumSize(420, 360)
        layout = QVBoxLayout(self)
        title = QLabel("Dall'immagine allo stencil")
        title.setStyleSheet("font-size: 22px; font-weight: 600; color: #087e82;")
        title.setWordWrap(True)
        layout.addWidget(title)
        self.guide = QTextBrowser(self)
        self.guide.setObjectName("quickStartGuide")
        self.guide.setAccessibleName("Guida rapida Stencil Studio")
        self.guide.setOpenLinks(False)
        self.guide.setOpenExternalLinks(False)
        self.guide.document().setDefaultStyleSheet(
            "body { font-size: 14px; } h2 { font-size: 17px; color: #087e82; margin-top: 16px; }"
            "p, li { line-height: 140%; }"
        )
        self.guide.setHtml(_GUIDE)
        layout.addWidget(self.guide, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Chiudi")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
