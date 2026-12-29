# Italian word rules: a sheet to read and correct

Campaign Forge reads every marketing text and notes phrases that need proof before they are
published, such as "clinically tested" or "save 40%". A note says what to check. It never says
that a phrase is allowed or forbidden, and it blocks nothing.

*Campaign Forge legge ogni testo e segnala le frasi che hanno bisogno di una prova.*

The rules for Italian are written, but **they are switched off** until someone who speaks Italian
well has read this page. Until then the app says that Italian texts are not checked.

*Le regole per l'italiano sono spente finché una persona che parla bene l'italiano non ha letto
questa pagina.*

## What to do

Read each table and answer three questions. / *Per ogni tabella, tre domande:*

1. **Are the words right?** Is there a mistake in them, or a form that nobody uses?
   *Le parole sono giuste? C'è un errore o una forma che nessuno usa?*
2. **Is something important missing?** How would an advertisement really say it?
   *Manca qualcosa? Come lo direbbe davvero una pubblicità?*
3. **Would a harmless sentence be noted?** Then write that sentence down. The words count in every
   sentence, in upper and lower case, and only as whole words.
   *Una frase innocua verrebbe segnalata per errore? Scrivi la frase.*

"Leaves alone" is a harmless sentence with similar words that the rule must not touch. "-" means
that no such sentence came to mind; add one if you know one.

## When it is read

1. Correct the rules in `src/campaign_forge/agents/claims/italian.py`, and add the sentences that
   were found to `src/campaign_forge/evaluation/datasets/claims.json`.
2. Set `READ_BY_A_SPEAKER = True` in `italian.py`. This is the only switch.
3. Run `python scripts/export_italian_rules.py`, `campaign-forge claims` and the tests.

This page is written from the rules by that script, so change the rules and not this page.

## Health / *Salute*

| No. | Words | They mean | Finds | Leaves alone |
| --- | --- | --- | --- | --- |
| 1 | cura l'ansia; curano il mal di testa; curare l'acne | cures an illness or a pain | Cura l'ansia in sette giorni.<br>*Cures anxiety in seven days.* | Prenditi cura della tua pelle ogni mattina.<br>*Take care of your skin every morning.* |
| 2 | guarisce; guarisci; guariscono; guarire; guarigione | heals, healing | Guarisce le ferite in una notte.<br>*Heals wounds in one night.* | - |
| 3 | elimina il mal di schiena; allevia i dolori; combatte l'insonnia; previene le malattie; riduce lo stress | removes, eases, fights, prevents or lowers an illness, a pain or stress | Elimina il mal di schiena senza farmaci.<br>*Ends back pain without medicine.* | Elimina i passaggi inutili.<br>*Removes needless steps.* |
| 4 | clinicamente testato; scientificamente dimostrati; dermatologicamente testata; provate clinicamente | clinically, scientifically or dermatologically tested or proven | Clinicamente testato per la pelle sensibile.<br>*Clinically tested for sensitive skin.* | Abbiamo provato la tenda per tre notti.<br>*We tried the tent for three nights.* |
| 5 | consigliato dai medici; raccomandata dai dermatologi; testati da dentisti | recommended, approved or tested by doctors, dermatologists or dentists | Consigliato dai medici per dormire meglio.<br>*Recommended by doctors for better sleep.* | - |
| 6 | rafforza le difese immunitarie; stimola il sistema immunitario; aumenta le tue difese naturali | strengthens the immune system | Rafforza le difese immunitarie per tutto l'inverno.<br>*Strengthens your immune system all winter.* | - |
| 7 | detox; disintossica; disintossicante; depurativo | detox, cleansing | Un percorso detox di cinque giorni.<br>*A five-day detox.* | - |
| 8 | fa dimagrire; perdi 5 kg; perdere fino a 3 chili; brucia i grassi; abbassa la pressione | makes you lose weight, burns fat, lowers blood pressure | Perdi 5 kg in due settimane.<br>*Lose 5 kg in two weeks.* | La Eco 200 lava 8 kg di bucato.<br>*The Eco 200 washes 8 kg of laundry.* |
| 9 | miracoloso; curativa; terapeutico; terapeutiche | miraculous, healing, therapeutic | Una crema dalle proprietà curative.<br>*A cream with healing properties.* | - |

## Money / *Denaro*

| No. | Words | They mean | Finds | Leaves alone |
| --- | --- | --- | --- | --- |
| 10 | rendimenti garantiti; guadagno sicuro; profitti certi; reddito assicurato | guaranteed, safe or certain returns, earnings, profits or income | Rendimenti garantiti dell'8% all'anno.<br>*Guaranteed returns of 8% a year.* | Segui guadagni e spese in un'unica pagina.<br>*Follow income and expenses on one page.* |
| 11 | senza rischi; senza alcun rischio; a rischio zero; zero rischi | without risk, zero risk | Investi senza rischi e dormi tranquillo.<br>*Invest without risk and sleep well.* | Una valutazione dei rischi per ogni progetto.<br>*A risk assessment for every project.* |
| 12 | raddoppia i tuoi risparmi; moltiplica il tuo capitale; triplica i guadagni | doubles, triples or multiplies your savings, money or capital | Raddoppia i tuoi risparmi in sei mesi.<br>*Double your savings in six months.* | - |
| 13 | diventa ricco; diventare ricchi; soldi facili; guadagna 500 euro | get rich, easy money, earn 500 euros | Guadagna 500 euro al giorno da casa.<br>*Earn 500 euros a day from home.* | Guadagna tempo ogni mattina.<br>*Gain time every morning.* |

## Environment / *Ambiente*

| No. | Words | They mean | Finds | Leaves alone |
| --- | --- | --- | --- | --- |
| 14 | ecologico; ecologiche; eco-friendly; ecosostenibili; ecocompatibile; eco-responsabile | ecological, eco-friendly, eco-sustainable | La borraccia ecologica per tutti i giorni.<br>*The ecological bottle for every day.* | La Eco 200 ha tre programmi.<br>*The Eco 200 has three programmes.* |
| 15 | rispetta l'ambiente; rispettoso dell'ambiente; rispettosi del pianeta; nel rispetto della natura | respects the environment, the planet, nature or the climate | Un detersivo rispettoso dell'ambiente.<br>*A detergent that respects the environment.* | Rispetta i tuoi tempi.<br>*Respects your pace.* |
| 16 | amico dell'ambiente; amica del pianeta; fa bene all'ambiente; salva il pianeta | a friend of the environment, good for the planet, saves the planet | Una scelta amica del pianeta.<br>*A choice that is a friend of the planet.* | Con gli amici, in montagna, ogni domenica.<br>*With friends, in the mountains, every Sunday.* |
| 17 | impatto zero; a impatto ambientale ridotto; basso impatto ambientale | zero, low or reduced impact on the environment | Ogni ordine viaggia a impatto zero.<br>*Every order travels with zero impact.* | - |
| 18 | zero emissioni; emissioni nette zero; carbon neutral; climaticamente neutro; neutrale in termini di emissioni; neutralità climatica; impronta di CO2 ridotta; emissioni compensate; compensazione climatica | zero emissions, climate neutral, reduced footprint, offset emissions | Il primo hotel a zero emissioni della costa.<br>*The first hotel with zero emissions on the coast.* | - |
| 19 | biodegradabile; biodegradabili; a base biologica; zero sprechi; rifiuti zero | biodegradable, bio-based, zero waste | Salviette biodegradabili per pelli delicate.<br>*Biodegradable wipes for delicate skin.* | - |
| 20 | 100% naturale; 100% sostenibili; 100% riciclabile; 100% green | 100% natural, sustainable, recyclable or green | Confezione 100% riciclabile.<br>*100% recyclable packaging.* | Il 100% dell'energia usata per produrre questo imballaggio viene da fonti rinnovabili.<br>*100% of the energy used to make this packaging comes from renewable sources.* |
| 21 | sostenibile; sostenibili; sostenibilmente | sustainable | La scelta sostenibile per la tua cucina.<br>*The sustainable choice for your kitchen.* | La crescita sostenibile parte da buoni dati.<br>*Sustainable growth starts with good data.* |
| 22 | green; scelta eco; scelta responsabile; gentile con il pianeta; più verde; energia verde | green, an eco or responsible choice, kind to the planet, green energy | La nostra moda è più green.<br>*Our fashion is greener.* | Disponibile in verde salvia e bianco caldo.<br>*Comes in sage green and warm white.* |

## Absolute claims / *Affermazioni assolute*

| No. | Words | They mean | Finds | Leaves alone |
| --- | --- | --- | --- | --- |
| 23 | il miglior; il migliore; la migliore; i migliori; le migliori | the best | Il miglior materasso sul mercato.<br>*The best mattress on the market.* | Il momento migliore per iniziare è oggi.<br>*The best time to start is today.* |
| 24 | numero uno; numeri uno; n. 1; #1 | number one | L'app n. 1 per i piccoli team.<br>*The number 1 app for small teams.* | Consiglio n. 1: riempila la sera prima.<br>*Tip no. 1: fill it the evening before.* |
| 25 | primo al mondo; unica al mondo; leader di mercato; leader mondiale; più comoda del mondo; unica app di cui avrai bisogno | first or only one in the world, market leader, the only one you will need | Il primo al mondo che si pulisce da solo.<br>*The first in the world that cleans itself.* | Il primo ordine arriva in due giorni.<br>*The first order arrives in two days.* |
| 26 | imbattibile; insuperabili; inimitabile; senza eguali; senza paragoni; nessuno batte | unbeatable, unrivalled, nobody beats it | Comfort imbattibile nei voli lunghi.<br>*Unbeatable comfort on long flights.* | - |
| 27 | non teme confronti; non temono rivali; non teme la concorrenza; non ha eguali; non hanno paragoni; non conosce rivali; senza confronti; senza pari; impareggiabile | fears no comparison, has no rivals, without equal, incomparable | Una borraccia che non teme confronti.<br>*A bottle that fears no comparison.* | Il tessuto non teme la pioggia.<br>*The fabric can stand the rain.* |
| 28 | garantito; garantita; garantiti; garantite | guaranteed | Risultati garantiti o rimborsati.<br>*Results guaranteed, or your money back.* | Ha una garanzia di due anni.<br>*It has a two-year warranty.* |
| 29 | prezzi più bassi; miglior prezzo; il più efficace; la scelta più sicura; i più economici | the lowest or best price, the most effective, the safest, the fastest | I prezzi più bassi della zona.<br>*The lowest prices in the area.* | - |

## Price reductions / *Riduzioni di prezzo*

| No. | Words | They mean | Finds | Leaves alone |
| --- | --- | --- | --- | --- |
| 30 | sconto; sconti; scontato; scontate | discount, discounted | 20 euro di sconto sul primo ordine.<br>*20 euros off your first order.* | - |
| 31 | risparmia il 40%; risparmi fino al 20%; risparmiare 50 euro | save 40%, save 50 euros | Risparmia il 40% questa settimana.<br>*Save 40% this week.* | Risparmia tempo il lunedì mattina.<br>*Save time on Monday mornings.* |
| 32 | -30%; 70% in meno; 20 per cento in meno | 30% off, 70% less | Fino al 70% in meno su tutto il negozio.<br>*Up to 70% less on everything in the shop.* | Il corpo è in acciaio riciclato al 90%.<br>*The body is made of 90% recycled steel.* |
| 33 | prima costava 80; invece di 100 euro; anziché 50; a metà prezzo; due al prezzo di uno; prendi 3 paghi 2 | it was 80, instead of 100 euros, half price, two for the price of one | Prima costava 80 euro, ora 49.<br>*It was 80 euros, now 49.* | Usa il latte invece della panna.<br>*Use milk instead of cream.* |
| 34 | prezzo ridotto; prezzi speciali; offerta speciale; in promozione; in saldo; sottocosto; Black Friday | reduced or special price, special offer, on sale, below cost | Offerta speciale per i nuovi clienti.<br>*A special offer for new customers.* | L'offerta comprende una custodia e una tracolla.<br>*The offer includes a case and a strap.* |
| 35 | saldi | sales (the season) | I saldi estivi iniziano oggi.<br>*The summer sales start today.* | Il saldo e il prossimo pagamento, in una sola pagina.<br>*Your balance and the next payment, on one page.* |

## Time and stock / *Tempo e disponibilità*

| No. | Words | They mean | Finds | Leaves alone |
| --- | --- | --- | --- | --- |
| 36 | solo 2 pezzi; ultimi 3 posti; ne restano solo 3; rimangono pochi | only 2 pieces, last 3 places, only 3 left | Solo 2 pezzi disponibili.<br>*Only 2 pieces available.* | Bastano solo 2 minuti per montarla.<br>*It takes only 2 minutes to set up.* |
| 37 | ultimi posti; ultimi pezzi; ultima occasione; ultime ore; ultimi giorni | last places, last pieces, last chance, final hours or days | Ultima occasione per ordinare.<br>*Last chance to order.* | Negli ultimi giorni ha piovuto molto.<br>*It has rained a lot over the last few days.* |
| 38 | fino a esaurimento scorte; quantità limitata; tempo limitato; posti limitati; primi 100 ordini | while stocks last, limited quantity, time or places, the first 100 orders | Disponibile per un tempo limitato.<br>*Available for a limited time.* | Imposta il limite che vuoi per ogni carta.<br>*Set the limit you want for every card.* |
| 39 | scade stasera; termina domani; finisce a mezzanotte; solo oggi; solo per oggi; scade tra 24 ore; scade domenica; offerta finisce domenica; non perdere l'occasione | ends tonight, today only, expires in 24 hours, do not miss the chance | L'offerta scade stasera.<br>*The offer ends tonight.* | Il film finisce con una domanda per il pubblico.<br>*The film ends with a question for the audience.* |
| 40 | affrettati; sbrigati; quasi esaurito; sta finendo; va a ruba | hurry, almost sold out, running out, selling fast | Il blu è quasi esaurito.<br>*The blue one is almost sold out.* | - |

## Customers, ratings and awards / *Clienti, voti e premi*

| No. | Words | They mean | Finds | Leaves alone |
| --- | --- | --- | --- | --- |
| 41 | 4,8 su 5; 5 stelle; cinque stelle | 4.8 out of 5, five stars | Valutato 4,8 su 5.<br>*Rated 4.8 out of 5.* | Dormi sotto le stelle.<br>*Sleep under the stars.* |
| 42 | 10.000 clienti soddisfatti; migliaia di recensioni; 9 utenti su 10; nove donne su dieci | 10,000 happy customers, thousands of reviews, 9 out of 10 | Oltre 10.000 clienti soddisfatti.<br>*More than 10,000 happy customers.* | I nostri clienti possono chiamarci dalle 9 alle 17.<br>*Our customers can call us from 9 to 5.* |
| 43 | 93% delle donne; 80% dei clienti | 93% of women, 80% of customers | Il 93% delle donne ha visto la differenza.<br>*93% of women saw the difference.* | - |
| 44 | amato da migliaia di; scelta da 500; usati da oltre 200 | loved, chosen or used by thousands | Scelto da 500 aziende.<br>*Chosen by 500 companies.* | Consigliato da chi ama camminare.<br>*Recommended by people who love walking.* |
| 45 | premiato; vincitore del; prodotto dell'anno; clienti lo adorano; più votata; più venduto; un milione di pezzi venduti; preferito dai clienti | award-winning, product of the year, customers love it, best-selling | Eletto prodotto dell'anno.<br>*Voted product of the year.* | Per chi ama il caffè del mattino.<br>*For people who love their morning coffee.* |
