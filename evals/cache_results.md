# Plan cache results

2026-12-02 · 37 questions in 11 groups ([repeats.jsonl](repeats.jsonl)) · now = Wed 2026-12-02 15:10 unless the item sets one

**Partial run:** the free daily quota ran out after 25 of 37 questions (12 errors count as misses, at $0). The first full run before the language fix: 12/14 paraphrases hit, 1 wrong hit (language), hit $0.00064 vs miss $0.00193, p50 1.0 s vs 2.4 s.

| metric | value |
|---|---|
| paraphrases that hit (after the first of each group) | 9/14 |
| near-misses that hit (must be 0) | 0/12 |
| wrong hits | 0 |
| cost per turn: hit / miss | $0.00066 / $0.00102 |
| latency p50: hit / miss | 1.2 s / 2.2 s |
| errors | 12 |

| group | question | kind | hit | key (where, categories, must_have, open_at, soft, lang, slot) |
|---|---|---|---|---|
| 1 | ramen near Kottbusser Tor | para | first | `['near', 38327, 800] [] [] None 'ramen'/dish en 15:00` |
| 1 | ramen near Kotti | para | hit | `['near', 38327, 800] [] [] None 'ramen'/dish en 15:00` |
| 1 | where can I get ramen near Kottbusser Tor? | para | hit | `['near', 38327, 800] [] [] None 'ramen'/dish en 15:00` |
| 1 | Ramen am Kottbusser Tor | miss: another language | – | `['near', 38327, 800] [] [] None 'ramen'/dish de 15:00` |
| 1 | ramen near Kottbusser Tor open on Friday at 19:00 | miss: a time | – | `['near', 38327, 800] [] [] {'day': 'Fr', 'time': '19:00'} 'ramen'/dish en 15:00` |
| 2 | quiet café in Kreuzberg with wifi | para | first | `['area', 363, 0] ['cafe'] ['wifi'] None 'quiet'/vibe en 15:00` |
| 2 | a quiet cafe with Wi-Fi in Kreuzberg | para | hit | `['area', 363, 0] ['cafe'] ['wifi'] None 'quiet'/vibe en 15:00` |
| 2 | quiet café in Kreuzberg with wifi and outdoor seating | miss: an extra must-have | – | `['area', 363, 0] ['cafe'] ['outdoor_seating', 'wifi'] None 'quiet'/vibe en 15:00` |
| 3 | cocktail bar open tonight in Friedrichshain | para | first | `['area', 381, 0] ['bar'] [] {'day': 'We', 'time': '20:00'} 'cocktail'/dish en 15:00` |
| 3 | which cocktail bars in Friedrichshain are open tonight? | para | hit | `['area', 381, 0] ['bar'] [] {'day': 'We', 'time': '20:00'} 'cocktail'/dish en 15:00` |
| 3 | cocktail bar open tonight in Neukölln | miss: another area | – | `['area', 404, 0] ['bar'] [] {'day': 'We', 'time': '20:00'} 'cocktail'/dish en 15:00` |
| 4 | beer garden in Prenzlauer Berg | para | first | `['area', 425, 0] ['biergarten'] [] None None/None en 15:00` |
| 4 | any beer gardens in Prenzlauer Berg? | para | hit | `['area', 425, 0] ['biergarten'] [] None None/None en 15:00` |
| 4 | Biergärten in Prenzlauer Berg? | miss: another language | – | `['area', 425, 0] ['biergarten'] [] None None/None de 15:00` |
| 5 | ice cream in Kreuzberg open now | para | first | `['area', 363, 0] ['ice_cream'] [] {'day': 'We', 'time': '15:00'} None/None en 15:00` |
| 5 | Kreuzberg ice cream that is open right now | para | hit | `['area', 363, 0] ['ice_cream'] [] {'day': 'We', 'time': '15:00'} None/None en 15:00` |
| 5 | ice cream in Kreuzberg open now | miss: another time slot | – | `['area', 363, 0] ['ice_cream'] [] {'day': 'We', 'time': '15:30'} None/None en 15:30` |
| 6 | pizza in Mitte | para | first | `['area', 407, 0] [] [] None 'pizza'/dish en 15:00` |
| 6 | where can I get pizza in Mitte? | para | hit | `['area', 407, 0] [] [] None 'pizza'/dish en 15:00` |
| 6 | pizza places in Mitte | para | hit | `['area', 407, 0] [] [] None 'pizza'/dish en 15:00` |
| 6 | pizza in Mitte with vegan options | miss: an extra must-have | – | `['area', 407, 0] [] ['vegan'] None 'pizza'/dish en 15:00` |
| 7 | bakery near Hermannplatz | para | first | `['near', 38285, 800] ['bakery'] [] None None/None en 15:00` |
| 7 | is there a bakery near Hermannplatz? | para | hit | `['near', 38285, 800] ['bakery'] [] None None/None en 15:00` |
| 7 | bakery near Hermannplatz open tomorrow for breakfast | miss: a time | – | `['near', 38285, 800] ['bakery'] [] {'day': 'Th', 'time': '09:00'} None/None en 15:00` |
| 8 | Café mit WLAN in Schöneberg | para | first | `['area', 361, 0] ['cafe'] ['wifi'] None None/None de 15:00` |
| 8 | Gibt es ein Café mit WLAN in Schöneberg? | para | – | `no key (clarify?)` |
| 8 | café with wifi in Schöneberg | miss: another language | – | `no key (clarify?)` |
| 9 | vegan dinner near Warschauer Straße | para | first | `no key (clarify?)` |
| 9 | vegan dinner near Warschauer Str. | para | – | `no key (clarify?)` |
| 9 | vegan dinner near Warschauer Straße still open at 22:30 | miss: a time | – | `no key (clarify?)` |
| 10 | wheelchair accessible restaurant in Moabit | para | first | `no key (clarify?)` |
| 10 | restaurant in Moabit with wheelchair access | para | – | `no key (clarify?)` |
| 10 | step-free restaurant in Moabit | para | – | `no key (clarify?)` |
| 10 | wheelchair accessible restaurant in Moabit | miss: another day | – | `no key (clarify?)` |
| 11 | Thai food near Schönhauser Allee | para | first | `no key (clarify?)` |
| 11 | thai near Schönhauser Allee | para | – | `no key (clarify?)` |
| 11 | Thai food near Schönhauser Allee at lunch | miss: a time | – | `no key (clarify?)` |
