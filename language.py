"""Normalize common Roman Hindi ordering phrases before extracting constraints."""

import re

UNITS = {
    w: n
    for n, names in enumerate(
        "ek one|do two|teen three|char chaar four|paanch panch five|chhe che six"
        "|saat seven|aath eight|nau nine|das ten".split("|"),
        1,
    )
    for w in names.split()
}
TENS = {
    w: n
    for n, names in {
        15: "pandrah fifteen",
        20: "bees twenty",
        25: "pachees",
        30: "tees thirty",
        40: "chalis chaalis forty",
        45: "paintalis",
        50: "pachas pachaas fifty",
        60: "saath sixty",
        70: "sattar seventy",
        80: "assi eighty",
        90: "nabbe ninety",
    }.items()
    for w in names.split()
}
ONE, TEN = "|".join(UNITS), "|".join(TENS)


def spoken_numbers(t):
    """Speech writes amounts as words. Code needs digits to enforce limits."""
    t = re.sub(r"\bdedh (?:sau|hundred)\b", "150", t)
    t = re.sub(r"\b(?:dhai|adhai) (?:sau|hundred)\b", "250", t)

    def big(m):
        lead = int(m[1]) if m[1].isdigit() else UNITS[m[1]]
        size = 100 if m[2] in ("sau", "hundred") else 1000
        return str(lead * size + TENS.get(m[3], 0))

    t = re.sub(
        rf"\b(\d|{ONE}) (sau|hundred|hazaar|hazar|thousand)(?: (?:and )?({TEN}))?\b",
        big,
        t,
    )
    return re.sub(
        rf"\b({TEN})(?= (?:min|rupa|rupe|rupy|rs\b))", lambda m: str(TENS[m[1]]), t
    )


def normalize_request(text):
    t = " ".join(text.lower().strip(" !.?,।").split())
    t = spoken_numbers(re.sub(r"\b(?:kadhai|kadahi|karahi)\b", "kadai", t))
    # Devanagari limits, so code can enforce them even when the model reads the rest.
    t = re.sub(
        r"(?:₹\s*)?(\d+)\s*(?:रुपये|रुपए|रुपया|रु)?\s*(?:के अंदर|के अन्दर|से कम|तक)",
        r" under \1",
        t,
    )
    t = re.sub(r"(\d+)\s*मिनट", r"\1 min", " ".join(t.split()))
    # Short commands ignore the commas and full stops that speech adds.
    plain = " ".join(re.sub(r"[,.!?।]", " ", t).split())
    if plain in {
        "हाँ",
        "हां",
        "haan ji",
        "hanji",
        "haanji",
        "ha ji",
        "haan kar do",
        "haan confirm",
        "haan order kar do",
        "han",
        "ji haan",
        "haan ji order kar do",
        "ha order kar do",
        "haan place kar do",
        "yes order it",
        "yes confirm",
        "yes place order",
        "yes place the order",
        "yes please place the order",
    }:
        return "yes"
    if plain in {
        "नहीं",
        "nahi",
        "nhi",
        "nahin",
        "rehne do",
        "nahi rehne do",
        "ruk jao",
        "mat karo",
        "order mat karo",
        "cancel mat karo",
        "nahi chahiye",
    }:
        return "no"
    if re.search(
        r"\b(?:order|cancel|add|place|confirm)\s+mat\s+(?:kar|karo|karna|kijiye)\b",
        plain,
    ):
        return "no"
    if re.fullmatch(
        r"(?:mera |mere |ye |yeh )?(?:order )?(?:cancel|radd) (?:kar do|kardo|karo|karna hai)",
        plain,
    ):
        return "cancel order"
    if re.search(
        r"\b(kahan|kaha|kidhar|kab aayega|kab ayega|kitni der|kab tak)\b", plain
    ) and re.search(r"order|delivery|khana|aayega|ayega", plain):
        return "track"
    if re.search(
        r"\bwhere(?:['’]?s| is)? (?:my |the )?(?:order|food|delivery)\b"
        r"|\bwhen (?:will|does) (?:my |the )?(?:order|food|delivery|it)\b.*\b(?:arrive|come|reach|get here)"
        r"|\border status\b",
        plain,
    ):
        return "track"
    if re.fullmatch(
        r"(?:mera |meri )?(?:roz ka|roz wala|usual|hamesha wala|regular|favourite|favorite)(?: khana| order)?(?: phir se| dobara| kar do| kardo| karo| mangwa do| de do| chahiye)*",
        plain,
    ):
        return "my usual"
    if re.fullmatch(
        r"(?:mera )?(?:pichla|pichhla|last|wahi|wohi|kal wala)(?: wala)?(?: order)?(?: phir se| dobara| repeat| kar do| kardo| karo| mangwa do| chahiye)*",
        plain,
    ):
        return "reorder"
    if re.fullmatch(
        r"(?:cart|basket|sab)(?: ko)? (?:khali|khaali|saaf|clear|hata)(?: kar do| kardo| karo| do)?",
        plain,
    ):
        return "clear"
    if re.fullmatch(
        r"(?:mera )?(?:cart|basket|bill|order)(?: mein kya hai| dikhao| dikha do| batao)",
        plain,
    ):
        return "preview"
    t = re.sub(
        r"\b(teen|char|chaar|paanch|panch|chhe|saat|aath|nau|das)\b",
        lambda m: dict(
            teen="3",
            char="4",
            chaar="4",
            paanch="5",
            panch="5",
            chhe="6",
            saat="7",
            aath="8",
            nau="9",
            das="10",
        )[m[0]],
        t,
    )
    m = re.fullmatch(
        r"(?:(?:isko|ise|ye|yeh|quantity|qty|iske|inki) )?(ek|do|\d+)(?: plate| plates| piece)? (?:kar do|kardo|karo|kar dena)",
        t,
    )
    if m:
        return "make it " + {"ek": "1", "do": "2"}.get(m[1], m[1])
    t = re.sub(
        r"\bdo (?=(?:log|logo|plate|piece|serving|masala|paneer|chicken|biryani|dosa|idli|veg|samosa|gulab|thali|chai|paratha|vada|salad|rice|roll|noodle|chole))",
        "two ",
        t,
    )
    t = re.sub(r"\b(?:hata do|hatao|nikaal do|nikal do)\b", "remove", t)
    t = re.sub(r"\b(?:ki jagah|ke badle|ke bajaye|ki jagah pe)\b", "for", t)
    if " for " in t and re.search(r"ki jagah|ke badle|ke bajaye", text.lower()):
        t = "swap " + t
    t = re.sub(
        r"\b(?:kam|thoda kam) (?:teekha|teekhi|tikha|tikhi|mirch|spicy)\b",
        "less spicy",
        t,
    )
    t = re.sub(
        r"\b(?:bina mirch|teekha nahi|tikha nahi|mirch nahi|halka masala)\b", "mild", t
    )
    t = re.sub(
        r"\b(?:teekha|teekhi|tikha|tikhi|chatpata|chatpati|masaledaar|masaledar)\b",
        "spicy",
        t,
    )
    t = re.sub(r"\b(?:shakahari|shaakahari|shakahaari|pure veg)\b", "vegetarian", t)
    t = re.sub(r"\b(?:meetha|mitha|mithai|meethi)\b", "dessert", t)
    t = re.sub(r"\b(?:halka|halka phulka)\b", "light lunch", t)
    t = re.sub(r"\b(?:mungfali|moongfali|moongphali|mungphali|singdana)\b", "peanut", t)
    t = re.sub(r"\b(?:doodh|dudh)\b", "dairy", t)
    t = re.sub(r"\b(?:anda|ande|anday)\b", "egg", t)
    t = re.sub(r"\b(?:kaju|badam|badaam|akhrot)\b", "tree nut", t)
    t = re.sub(r"\b(?:bina|bagair)\b", "without", t)
    t = re.sub(
        r"\b(peanuts?|dairy|gluten|soy|eggs?|tree nut|nuts?|shellfish|milk)\s+(?:se allergy|allergy|ke bina|mat (?:dalna|daalna|dalo|daalo)|nahi|nhi|bilkul nahi|free)\b",
        r"without \1",
        t,
    )
    t = re.sub(
        r"(\d+)\s*(?:minute|minutes|min|mins|minat)\s*(?:mein|me|ke andar)?",
        r"\1 min",
        t,
    )
    t = re.sub(
        r"₹?\s*(\d+)\s*(?:rs|rupees?|rupaye|rupay|rupye)?\s*(?:ke andar|ke neeche|ke niche|se kam|tak|se zyada nahi)",
        r" under \1",
        t,
    )
    t = re.sub(
        r"\b(?:bhai|yaar|mujhe|mere liye|chahiye|mangwa do|la do|de do|bhijwa do|order kar do|order kardo)\b",
        " ",
        t,
    )
    return " ".join(t.split()).strip(" ,.")
