# LC Stencil Studio 0.9.2-dev — elaborazione immagini

Il pannello **Stencil**, a destra della scheda CAD, è accessibile anche dal menu
Stencil > Elaborazione immagine e dalla barra degli strumenti.

1. Importare un PNG, JPG o BMP e selezionarlo.
2. Cambiare luminosità (-100/+100), contrasto (-100/+100) e soglia
   (0–255). Nero = area da rimuovere; bianco = materiale da conservare.
3. Invertire positivo/negativo se necessario. I pixel totalmente trasparenti
   rimangono bianchi anche con inversione attiva.
4. Abilitare Rimuovi sfondo uniforme per proteggere il colore dominante
   dei bordi; regolare la tolleranza 0–100. Solo i pixel simili connessi
   al perimetro vengono rimossi; non è una segmentazione AI di foto complesse.
5. Pulire dettagli piccoli impostando l'area minima in pixel sorgente al
   quadrato. I ritagli neri più piccoli del limite vengono rimossi; i fori
   bianchi più piccoli vengono riempiti solo se interni, mai se comunicanti
   con il bordo o con trasparenza/sfondo rimosso. Zero disattiva il filtro.
6. Verificare l'anteprima e, se serve, rigenerare i ponticelli dal menu
   Stencil. Una nuova elaborazione invalida i ponticelli precedenti.

**Non distruttivo:** ogni risultato parte dal PNG originale immutato.
Le modifiche al singolo elemento non modificano altre copie; Mostra
originale conserva le regolazioni, Azzera regolazioni ripristina i valori
predefiniti. Le regolazioni sono salvate come proprietà opzionale
`processing` di ogni elemento nel formato LCS v2. I progetti precedenti
privi di tale proprietà usano i valori predefiniti. Versioni precedenti del
programma potrebbero ignorare queste nuove proprietà e riprodurre
un'anteprima differente: mantenere una copia di sicurezza.

**Responsività:** l'elaborazione raster del pannello avviene in una coda
di lavoro con un solo worker e aggiornamenti accorpati. Il salvataggio
attende che i risultati siano stati applicati; eventuali risultati obsoleti
o relativi a elementi eliminati sono ignorati. L'originale e le misure CAD
restano intatti. Sono ammessi fino a 2 milioni di pixel per anteprima;
ridurre immagini più grandi prima dell'importazione.

**Limiti:** l'anteprima è raster, non ancora un tracciato vettoriale
esportabile da taglio. La rimozione dello sfondo funziona meglio con bordi
uniformi e contrasto netto. Prima della distribuzione stabile occorrono
collaudo Windows, immagini di produzione e prove fisiche su materiale.
