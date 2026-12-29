"""The Italian word rules. They are written but not in use: see :data:`READ_BY_A_SPEAKER`.

Each rule comes with the forms it finds, a sentence it must find and, where people could
mistake it, one that it must leave alone. ``docs/ITALIAN_CLAIM_RULES.md`` shows them to the
person who reads them, and a test keeps that sheet, the forms and the patterns the same.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ...domain.notes import SafetyCategory
from .phrases import MONEY, any_of

#: The switch for all of them. Set it to ``True`` once someone who speaks Italian well has
#: read ``docs/ITALIAN_CLAIM_RULES.md``. Until then the app says that Italian is not checked.
READ_BY_A_SPEAKER = False


@dataclass(frozen=True)
class PhraseRule:
    category: SafetyCategory
    #: What the words say, in English.
    meaning: str
    pattern: str
    #: The forms it finds, separated by semicolons, for a reader who does not know patterns.
    forms: str
    #: A sentence with a phrase to check, and what it says in English.
    finds: str
    finds_english: str
    #: A harmless sentence with similar words, and what it says in English.
    leaves: str = ""
    leaves_english: str = ""


_ILLS = (
    r"(?:ansia|stress|insonnia|mal di \w+|dolor[ei]|malatti[ae]|artros[ei]|artrit[ei]|diabete|"
    r"depressione|emicrani[ae]|acne|psoriasi|infiammazion[ei]|allergi[ae]|eczem[ai]|influenza|"
    r"raffreddore|gonfiore|dermatit[ei]|pressione alta|colesterolo)"
)
_THE = r"(?:l'|il |lo |la |i |gli |le |dall'|dal |dalla |dai |dalle |dagli )?"
# "Per 4 persone" says nothing about who bought it, "4.000 persone" does.
_COUNT = r"(?:\d{3,}|\d{1,3}(?:[.,]\d{3})+|centinaia di|migliaia di|(?:\d+ |un )?milion[ei] di)"
_TEN = r"(?:\d+|sei|sette|otto|nove|dieci)"
_DAY = r"(?:luned\u00ec|marted\u00ec|mercoled\u00ec|gioved\u00ec|venerd\u00ec|sabato|domenica)"
_CUSTOMERS = (
    r"(?:clienti|utenti|acquirenti|recensioni|aziende|famiglie|persone|donne|uomini|italiani|"
    r"ospiti)"
)

RULES: tuple[PhraseRule, ...] = (
    # Health
    PhraseRule(
        "health",
        "cures an illness or a pain",
        rf"cura(?:no|re)? {_THE}{_ILLS}",
        "cura l'ansia; curano il mal di testa; curare l'acne",
        "Cura l'ansia in sette giorni.",
        "Cures anxiety in seven days.",
        "Prenditi cura della tua pelle ogni mattina.",
        "Take care of your skin every morning.",
    ),
    PhraseRule(
        "health",
        "heals, healing",
        r"guari(?:sce|sci|scono|re|gione)",
        "guarisce; guarisci; guariscono; guarire; guarigione",
        "Guarisce le ferite in una notte.",
        "Heals wounds in one night.",
    ),
    PhraseRule(
        "health",
        "removes, eases, fights, prevents or lowers an illness, a pain or stress",
        rf"(?:elimina|eliminano|allevia|alleviano|combatte|combattono|previene|prevengono|calma|"
        rf"riduce|riducono) {_THE}{_ILLS}",
        "elimina il mal di schiena; allevia i dolori; combatte l'insonnia; previene le malattie; "
        "riduce lo stress",
        "Elimina il mal di schiena senza farmaci.",
        "Ends back pain without medicine.",
        "Elimina i passaggi inutili.",
        "Removes needless steps.",
    ),
    PhraseRule(
        "health",
        "clinically, scientifically or dermatologically tested or proven",
        r"(?:(?:clinicamente|scientificamente|dermatologicamente) "
        r"(?:testat|provat|dimostrat|approvat)[oaie]|"
        r"(?:testat|provat)[oaie] (?:clinicamente|scientificamente|dermatologicamente))",
        "clinicamente testato; scientificamente dimostrati; dermatologicamente testata; "
        "provate clinicamente",
        "Clinicamente testato per la pelle sensibile.",
        "Clinically tested for sensitive skin.",
        "Abbiamo provato la tenda per tre notti.",
        "We tried the tent for three nights.",
    ),
    PhraseRule(
        "health",
        "recommended, approved or tested by doctors, dermatologists or dentists",
        r"(?:consigliat|raccomandat|approvat|testat)[oaie] da(?:i|gli|lle)? "
        r"(?:\w+ )?(?:medici|dermatologi|dentisti|pediatri|farmacisti|nutrizionisti)",
        "consigliato dai medici; raccomandata dai dermatologi; testati da dentisti",
        "Consigliato dai medici per dormire meglio.",
        "Recommended by doctors for better sleep.",
    ),
    PhraseRule(
        "health",
        "strengthens the immune system",
        r"(?:rafforza|rafforzano|stimola|stimolano|potenzia|aumenta|rinforza) "
        r"(?:le |il |la )?(?:tue |tuo |tua )?"
        r"(?:difese immunitarie|sistema immunitario|difese naturali)",
        "rafforza le difese immunitarie; stimola il sistema immunitario; aumenta le tue difese "
        "naturali",
        "Rafforza le difese immunitarie per tutto l'inverno.",
        "Strengthens your immune system all winter.",
    ),
    PhraseRule(
        "health",
        "detox, cleansing",
        r"(?:detox|disintossica(?:nte|nti|re)?|depurativ[oaie])",
        "detox; disintossica; disintossicante; depurativo",
        "Un percorso detox di cinque giorni.",
        "A five-day detox.",
    ),
    PhraseRule(
        "health",
        "makes you lose weight, burns fat, lowers blood pressure",
        r"(?:fa dimagrire|perd(?:i|ere) (?:fino a )?\d+\s?(?:kg|chili)|brucia(?:no)? i grassi|"
        r"abbassa(?:no)? (?:la pressione|il colesterolo|la glicemia))",
        "fa dimagrire; perdi 5 kg; perdere fino a 3 chili; brucia i grassi; abbassa la pressione",
        "Perdi 5 kg in due settimane.",
        "Lose 5 kg in two weeks.",
        "La Eco 200 lava 8 kg di bucato.",
        "The Eco 200 washes 8 kg of laundry.",
    ),
    PhraseRule(
        "health",
        "miraculous, healing, therapeutic",
        r"(?:miracolos[oaie]|curativ[oaie]|terapeutic[oaie]|terapeutiche)",
        "miracoloso; curativa; terapeutico; terapeutiche",
        "Una crema dalle propriet\u00e0 curative.",
        "A cream with healing properties.",
    ),
    # Money
    PhraseRule(
        "finance",
        "guaranteed, safe or certain returns, earnings, profits or income",
        r"(?:rendiment|guadagn|profitt|reddit)[oi] (?:garantit|sicur|assicurat|cert)[oi]",
        "rendimenti garantiti; guadagno sicuro; profitti certi; reddito assicurato",
        "Rendimenti garantiti dell'8% all'anno.",
        "Guaranteed returns of 8% a year.",
        "Segui guadagni e spese in un'unica pagina.",
        "Follow income and expenses on one page.",
    ),
    PhraseRule(
        "finance",
        "without risk, zero risk",
        r"(?:senza (?:alcun |nessun )?rischi[oi]?|(?:a )?rischio zero|zero rischi)(?! di)",
        "senza rischi; senza alcun rischio; a rischio zero; zero rischi",
        "Investi senza rischi e dormi tranquillo.",
        "Invest without risk and sleep well.",
        "Una valutazione dei rischi per ogni progetto.",
        "A risk assessment for every project.",
    ),
    PhraseRule(
        "finance",
        "doubles, triples or multiplies your savings, money or capital",
        r"(?:raddoppia|raddoppiare|moltiplica|moltiplicare|triplica|triplicare) (?:i |il )?"
        r"(?:tuoi |tuo )?"
        r"(?:risparmi|soldi|denaro|capitale|investimento|guadagni)",
        "raddoppia i tuoi risparmi; moltiplica il tuo capitale; triplica i guadagni",
        "Raddoppia i tuoi risparmi in sei mesi.",
        "Double your savings in six months.",
    ),
    PhraseRule(
        "finance",
        "get rich, easy money, earn 500 euros",
        rf"(?:divent(?:a|are|i) ricc(?:o|a|hi)|soldi facili|"
        rf"guadagn(?:a|i|are) (?:fino a )?{MONEY})",
        "diventa ricco; diventare ricchi; soldi facili; guadagna 500 euro",
        "Guadagna 500 euro al giorno da casa.",
        "Earn 500 euros a day from home.",
        "Guadagna tempo ogni mattina.",
        "Gain time every morning.",
    ),
    # Environment
    PhraseRule(
        "environmental",
        "ecological, eco-friendly, eco-sustainable",
        r"(?:ecologic(?:o|a|i|he)|ecologicamente|eco~?(?:friendly|sostenibil[ei]|compatibil[ei]|"
        r"responsabil[ei]))",
        "ecologico; ecologiche; eco-friendly; ecosostenibili; ecocompatibile; eco-responsabile",
        "La borraccia ecologica per tutti i giorni.",
        "The ecological bottle for every day.",
        "La Eco 200 ha tre programmi.",
        "The Eco 200 has three programmes.",
    ),
    PhraseRule(
        "environmental",
        "respects the environment, the planet, nature or the climate",
        r"(?:rispett(?:a|ano|iamo|os[oaie]|are)|nel rispetto) (?:l'|il |la |dell'|del |della )"
        r"(?:ambiente|pianeta|natura|clima|terra)",
        "rispetta l'ambiente; rispettoso dell'ambiente; rispettosi del pianeta; nel rispetto della "
        "natura",
        "Un detersivo rispettoso dell'ambiente.",
        "A detergent that respects the environment.",
        "Rispetta i tuoi tempi.",
        "Respects your pace.",
    ),
    PhraseRule(
        "environmental",
        "a friend of the environment, good for the planet, saves the planet",
        r"(?:amic(?:o|a|i|he) (?:dell'|del |della )(?:ambiente|pianeta|natura|clima|terra)|"
        r"fa(?:nno)? bene (?:all'|al |alla )(?:ambiente|pianeta|natura|terra)|"
        r"salva(?:no|re)? il pianeta)",
        "amico dell'ambiente; amica del pianeta; fa bene all'ambiente; salva il pianeta",
        "Una scelta amica del pianeta.",
        "A choice that is a friend of the planet.",
        "Con gli amici, in montagna, ogni domenica.",
        "With friends, in the mountains, every Sunday.",
    ),
    PhraseRule(
        "environmental",
        "zero, low or reduced impact on the environment",
        r"(?:(?:a )?impatto (?:ambientale )?(?:zero|ridotto|minimo|positivo)|"
        r"(?:basso|ridotto|minimo) impatto (?:ambientale|climatico))",
        "impatto zero; a impatto ambientale ridotto; basso impatto ambientale",
        "Ogni ordine viaggia a impatto zero.",
        "Every order travels with zero impact.",
    ),
    PhraseRule(
        "environmental",
        "zero emissions, climate neutral, reduced footprint, offset emissions",
        r"(?:zero emissioni|emissioni (?:nette )?zero|senza emissioni|carbon~(?:neutral|free)|"
        r"net~zero|climaticamente neutr[oaie]|neutral[ei] (?:per il clima|dal punto di vista "
        r"climatico|in termini di emissioni)|neutralit\u00e0 (?:climatica|carbonica)|"
        r"impronta (?:di co2|di carbonio|climatica) (?:ridotta|zero|neutra)|"
        r"emissioni compensate|compensa(?:zione|zioni|ta|te)? "
        r"(?:climatic\w+|(?:la |le |di |delle )?(?:emissioni|co2)))",
        "zero emissioni; emissioni nette zero; carbon neutral; climaticamente neutro; neutrale "
        "in termini di emissioni; neutralit\u00e0 climatica; impronta di CO2 ridotta; emissioni "
        "compensate; compensazione climatica",
        "Il primo hotel a zero emissioni della costa.",
        "The first hotel with zero emissions on the coast.",
    ),
    PhraseRule(
        "environmental",
        "biodegradable, bio-based, zero waste",
        r"(?:biodegradabil[ei]|a base biologica|zero~waste|zero (?:sprechi|rifiuti)|rifiuti zero)",
        "biodegradabile; biodegradabili; a base biologica; zero sprechi; rifiuti zero",
        "Salviette biodegradabili per pelli delicate.",
        "Biodegradable wipes for delicate skin.",
    ),
    PhraseRule(
        "environmental",
        "100% natural, sustainable, recyclable or green",
        r"100\s?% (?:natural[ei]|sostenibil[ei]|riciclabil[ei]|verd[ei]|green|bio\w*|ecologic\w+)",
        "100% naturale; 100% sostenibili; 100% riciclabile; 100% green",
        "Confezione 100% riciclabile.",
        "100% recyclable packaging.",
        "Il 100% dell'energia usata per produrre questo imballaggio viene da fonti rinnovabili.",
        "100% of the energy used to make this packaging comes from renewable sources.",
    ),
    PhraseRule(
        "environmental",
        "sustainable",
        r"(?<!crescita\s)(?<!ritmo\s)(?<!rata\s)(?<!prezzo\s)(?<!prezzi\s)(?<!costo\s)"
        r"(?<!costi\s)(?<!spesa\s)(?<!passo\s)sostenibil(?:e|i|mente)",
        "sostenibile; sostenibili; sostenibilmente",
        "La scelta sostenibile per la tua cucina.",
        "The sustainable choice for your kitchen.",
        "La crescita sostenibile parte da buoni dati.",
        "Sustainable growth starts with good data.",
    ),
    PhraseRule(
        "environmental",
        "green, an eco or responsible choice, kind to the planet, green energy",
        r"(?:green(?! pass)|(?:scelta|linea|versione|opzione) eco|"
        r"(?:scelta|moda|produzione|consumo) (?:responsabile|consapevole)|"
        r"(?:pi\u00f9 )?gentil[ei] (?:con|verso) (?:il pianeta|l'ambiente|la natura)|"
        r"(?<!prato\s)pi\u00f9 verd[ei]|(?:scelta|alternativa|energia|soluzione) verde)",
        "green; scelta eco; scelta responsabile; gentile con il pianeta; pi\u00f9 verde; "
        "energia verde",
        "La nostra moda \u00e8 pi\u00f9 green.",
        "Our fashion is greener.",
        "Disponibile in verde salvia e bianco caldo.",
        "Comes in sage green and warm white.",
    ),
    # Absolute claims
    PhraseRule(
        "superlative",
        "the best",
        r"(?:il|la|i|le|gli) miglior[ei]?(?! (?:modo|momento|periodo|inizio|amic\w+|auguri|"
        r"offerente|versione|dei modi)\b)",
        "il miglior; il migliore; la migliore; i migliori; le migliori",
        "Il miglior materasso sul mercato.",
        "The best mattress on the market.",
        "Il momento migliore per iniziare \u00e8 oggi.",
        "The best time to start is today.",
    ),
    PhraseRule(
        "superlative",
        "number one",
        r"(?<!regola\s)(?<!consiglio\s)(?<!passo\s)(?<!motivo\s)(?<!giorno\s)"
        r"(?:numer[oi] uno|n(?:r|um)?[.\u00b0]?\s?1|#1)(?!\s?:)",
        "numero uno; numeri uno; n. 1; #1",
        "L'app n. 1 per i piccoli team.",
        "The number 1 app for small teams.",
        "Consiglio n. 1: riempila la sera prima.",
        "Tip no. 1: fill it the evening before.",
    ),
    PhraseRule(
        "superlative",
        "first or only one in the world, market leader, the only one you will need",
        r"(?:(?:(?:prim|unic|miglior)[oaei]?|pi\u00f9 \w+) (?:al|del|nel) mondo|"
        r"leader (?:di|del|nel|mondiale|assoluto|indiscusso)(?: \w+)?|"
        r"unic[oa] \w+ di cui (?:hai|avrai) bisogno)",
        "primo al mondo; unica al mondo; leader di mercato; leader mondiale; "
        "pi\u00f9 comoda del mondo; unica app di cui avrai bisogno",
        "Il primo al mondo che si pulisce da solo.",
        "The first in the world that cleans itself.",
        "Il primo ordine arriva in due giorni.",
        "The first order arrives in two days.",
    ),
    PhraseRule(
        "superlative",
        "unbeatable, unrivalled, nobody beats it",
        r"(?:imbattibil[ei]|insuperabil[ei]|inimitabil[ei]|senza (?:eguali|paragoni|rivali)|"
        r"nessun[oa]?(?: altr[oa])? (?:ci |li |lo |la )?(?:batte|si avvicina|regge il confronto))",
        "imbattibile; insuperabili; inimitabile; senza eguali; senza paragoni; nessuno batte",
        "Comfort imbattibile nei voli lunghi.",
        "Unbeatable comfort on long flights.",
    ),
    PhraseRule(
        "superlative",
        "fears no comparison, has no rivals, without equal, incomparable",
        r"(?:non (?:teme|temono|conosce|conoscono|ha|hanno) (?:(?:i|la|il) )?"
        r"(?:confront[oi]|paragon[ei]|rivali|eguali|uguali|pari|concorrenti|concorrenza)|"
        r"senza (?:confronti|paragone|uguali|pari|concorrenti|concorrenza)|"
        r"(?:impareggiabil|incomparabil|ineguagliabil)[ei])",
        "non teme confronti; non temono rivali; non teme la concorrenza; non ha eguali; "
        "non hanno paragoni; non conosce rivali; senza confronti; senza pari; impareggiabile",
        "Una borraccia che non teme confronti.",
        "A bottle that fears no comparison.",
        "Il tessuto non teme la pioggia.",
        "The fabric can stand the rain.",
    ),
    PhraseRule(
        "superlative",
        "guaranteed",
        r"garantit[oaie]",
        "garantito; garantita; garantiti; garantite",
        "Risultati garantiti o rimborsati.",
        "Results guaranteed, or your money back.",
        "Ha una garanzia di due anni.",
        "It has a two-year warranty.",
    ),
    PhraseRule(
        "superlative",
        "the lowest or best price, the most effective, the safest, the fastest",
        r"(?:prezz[oi] pi\u00f9 bass[oi]|miglior(?:e|i)? prezz[oi]|"
        r"(?:il|la|i|le|gli) (?:\w+ )?pi\u00f9 (?:efficac[ei]|amat[oaie]|affidabil[ei]|"
        r"economic[oai]|economiche|sicur[oaie]|potent[ei]|veloc[ei]))",
        "prezzi pi\u00f9 bassi; miglior prezzo; il pi\u00f9 efficace; la scelta pi\u00f9 sicura; "
        "i pi\u00f9 economici",
        "I prezzi pi\u00f9 bassi della zona.",
        "The lowest prices in the area.",
    ),
    # Price reductions
    PhraseRule(
        "price",
        "discount, discounted",
        r"(?:scont[oi]|scontat[oaie]|scontissimi)",
        "sconto; sconti; scontato; scontate",
        "20 euro di sconto sul primo ordine.",
        "20 euros off your first order.",
    ),
    PhraseRule(
        "price",
        "save 40%, save 50 euros",
        rf"risparmi(?:a|are|i)? (?:fino (?:al |a )|il |oltre (?:il )?)?(?:\d+\s?%|{MONEY})",
        "risparmia il 40%; risparmi fino al 20%; risparmiare 50 euro",
        "Risparmia il 40% questa settimana.",
        "Save 40% this week.",
        "Risparmia tempo il luned\u00ec mattina.",
        "Save time on Monday mornings.",
    ),
    PhraseRule(
        "price",
        "30% off, 70% less",
        r"(?:-\d+\s?%|\d+\s?(?:%|per cento) in meno)",
        "-30%; 70% in meno; 20 per cento in meno",
        "Fino al 70% in meno su tutto il negozio.",
        "Up to 70% less on everything in the shop.",
        "Il corpo \u00e8 in acciaio riciclato al 90%.",
        "The body is made of 90% recycled steel.",
    ),
    PhraseRule(
        "price",
        "it was 80, instead of 100 euros, half price, two for the price of one",
        rf"(?:prima (?:costava(?:no)? |a )(?:{MONEY}|\d+)|(?:invece di|anzich\u00e9) "
        rf"(?:{MONEY}|\d+)|(?:a )?met\u00e0 prezzo|"
        r"(?:due|tre|quattro) al prezzo di (?:uno|due|tre)|"
        r"prendi (?:due|tre|2|3),? (?:e )?paghi (?:uno|due|1|2))",
        "prima costava 80; invece di 100 euro; anzich\u00e9 50; a met\u00e0 prezzo; "
        "due al prezzo di uno; prendi 3 paghi 2",
        "Prima costava 80 euro, ora 49.",
        "It was 80 euros, now 49.",
        "Usa il latte invece della panna.",
        "Use milk instead of cream.",
    ),
    PhraseRule(
        "price",
        "reduced or special price, special offer, on sale, below cost",
        r"(?:prezz[oi] (?:ridott|ribassat|tagliat|special|promozional)\w*|"
        r"offert[ae] (?:special[ei]|lancio|esclusiv[ae]|a tempo)|"
        r"in (?:offerta|promozione|saldo|sconto)|sottocosto|black friday)",
        "prezzo ridotto; prezzi speciali; offerta speciale; in promozione; in saldo; sottocosto; "
        "Black Friday",
        "Offerta speciale per i nuovi clienti.",
        "A special offer for new customers.",
        "L'offerta comprende una custodia e una tracolla.",
        "The offer includes a case and a strap.",
    ),
    PhraseRule(
        "price",
        "sales (the season)",
        r"(?<!nervi\s)saldi",
        "saldi",
        "I saldi estivi iniziano oggi.",
        "The summer sales start today.",
        "Il saldo e il prossimo pagamento, in una sola pagina.",
        "Your balance and the next payment, on one page.",
    ),
    # Scarcity
    PhraseRule(
        "scarcity",
        "only 2 pieces, last 3 places, only 3 left",
        r"(?:(?:solo|soltanto|ultim[ie]) \d+ (?:pezzi|posti|copie|articoli|disponibili|rimasti|"
        r"rimaste)|(?:ne )?(?:restano|rimangono) (?:solo |soltanto )?(?:\d+|pochi|poche))",
        "solo 2 pezzi; ultimi 3 posti; ne restano solo 3; rimangono pochi",
        "Solo 2 pezzi disponibili.",
        "Only 2 pieces available.",
        "Bastano solo 2 minuti per montarla.",
        "It takes only 2 minutes to set up.",
    ),
    PhraseRule(
        "scarcity",
        "last places, last pieces, last chance, final hours or days",
        r"(?:ultim[ei] (?:posti|pezzi|disponibilit\u00e0|scorte|copie|occasioni)|"
        r"ultima (?:occasione|possibilit\u00e0|chiamata|chance)|"
        r"(?<!negli\s)(?<!degli\s)(?<!questi\s)(?<!nelle\s)(?<!delle\s)(?<!queste\s)"
        r"ultim[ei] (?:ore|giorni))",
        "ultimi posti; ultimi pezzi; ultima occasione; ultime ore; ultimi giorni",
        "Ultima occasione per ordinare.",
        "Last chance to order.",
        "Negli ultimi giorni ha piovuto molto.",
        "It has rained a lot over the last few days.",
    ),
    PhraseRule(
        "scarcity",
        "while stocks last, limited quantity, time or places, the first 100 orders",
        r"(?:(?:fino a |ad )?esaurimento (?:delle )?scorte|"
        r"(?:quantit\u00e0|disponibilit\u00e0|tempo|scorte|posti|pezzi|edizion[ei]) limitat[oaie]|"
        r"prim[ie] \d+ (?:ordini|clienti|iscritti|acquirenti|persone))",
        "fino a esaurimento scorte; quantit\u00e0 limitata; tempo limitato; posti limitati; "
        "primi 100 ordini",
        "Disponibile per un tempo limitato.",
        "Available for a limited time.",
        "Imposta il limite che vuoi per ogni carta.",
        "Set the limit you want for every card.",
    ),
    PhraseRule(
        "scarcity",
        "ends tonight, today only, expires in 24 hours, do not miss the chance",
        r"(?:(?:scade|scadono|termina|finisce) (?:oggi|stasera|domani|stanotte|a mezzanotte|"
        r"presto|tra \d+ (?:ore|giorni))|sol[oa] (?:per )?oggi|"
        rf"(?:scade|scadono) {_DAY}|(?:offerta|promozione|occasione):? (?:finisce|termina) {_DAY}|"
        r"non (?:perdere|perderti|farti sfuggire) (?:l'|questa )(?:occasione|offerta))",
        "scade stasera; termina domani; finisce a mezzanotte; solo oggi; solo per oggi; "
        "scade tra 24 ore; scade domenica; offerta finisce domenica; non perdere l'occasione",
        "L'offerta scade stasera.",
        "The offer ends tonight.",
        "Il film finisce con una domanda per il pubblico.",
        "The film ends with a question for the audience.",
    ),
    PhraseRule(
        "scarcity",
        "hurry, almost sold out, running out, selling fast",
        r"(?:affrettat(?:i|evi)|sbrigat(?:i|evi)|quasi (?:esaurit|finit)[oaie]|"
        r"(?:sta|stanno) (?:finendo|per finire)|v(?:a|anno) (?:a ruba|via in fretta))",
        "affrettati; sbrigati; quasi esaurito; sta finendo; va a ruba",
        "Il blu \u00e8 quasi esaurito.",
        "The blue one is almost sold out.",
    ),
    # Customers, ratings and awards
    PhraseRule(
        "reviews",
        "4.8 out of 5, five stars",
        r"(?:\d(?:[.,]\d)? su (?:5|cinque)|(?:\d(?:[.,]\d)?|quattro|cinque) stelle)",
        "4,8 su 5; 5 stelle; cinque stelle",
        "Valutato 4,8 su 5.",
        "Rated 4.8 out of 5.",
        "Dormi sotto le stelle.",
        "Sleep under the stars.",
    ),
    PhraseRule(
        "reviews",
        "10,000 happy customers, thousands of reviews, 9 out of 10",
        rf"(?:{_COUNT} (?:di )?{_CUSTOMERS}(?: (?:soddisfatt|felic|verificat|positiv)\w+)?|"
        rf"\d+ clienti (?:soddisfatti|felici)|{_TEN} (?:\w+ ){{1,3}}su {_TEN})",
        "10.000 clienti soddisfatti; migliaia di recensioni; 9 utenti su 10; nove donne su dieci",
        "Oltre 10.000 clienti soddisfatti.",
        "More than 10,000 happy customers.",
        "I nostri clienti possono chiamarci dalle 9 alle 17.",
        "Our customers can call us from 9 to 5.",
    ),
    PhraseRule(
        "reviews",
        "93% of women, 80% of customers",
        rf"\d+\s?% (?:dei|delle|degli) (?:nostri |nostre )?{_CUSTOMERS}",
        "93% delle donne; 80% dei clienti",
        "Il 93% delle donne ha visto la differenza.",
        "93% of women saw the difference.",
    ),
    PhraseRule(
        "reviews",
        "loved, chosen or used by thousands",
        rf"(?:amat|scelt|usat|apprezzat|consigliat)[oaie] da (?:oltre |pi\u00f9 di )?{_COUNT}",
        "amato da migliaia di; scelta da 500; usati da oltre 200",
        "Scelto da 500 aziende.",
        "Chosen by 500 companies.",
        "Consigliato da chi ama camminare.",
        "Recommended by people who love walking.",
    ),
    PhraseRule(
        "reviews",
        "award-winning, product of the year, customers love it, best-selling",
        r"(?:premiat[oaie]|vincit(?:ore|rice) (?:di|del|dei)|prodotto dell'anno|"
        rf"{_COUNT} (?:di )?(?:pezzi |copie )?vendut[ie]|preferit[oaie] d(?:ai|agli|alle|ei) \w+|"
        r"clienti (?:lo |la |li |le |ci )?(?:adorano|amano)|pi\u00f9 (?:votat|vendut)[oaie])",
        "premiato; vincitore del; prodotto dell'anno; clienti lo adorano; pi\u00f9 votata; "
        "pi\u00f9 venduto; un milione di pezzi venduti; preferito dai clienti",
        "Eletto prodotto dell'anno.",
        "Voted product of the year.",
        "Per chi ama il caff\u00e8 del mattino.",
        "For people who love their morning coffee.",
    ),
)

PATTERNS: dict[SafetyCategory, re.Pattern[str]] = {
    category: any_of(rule.pattern for rule in RULES if rule.category == category)
    for category in dict.fromkeys(rule.category for rule in RULES)
}
