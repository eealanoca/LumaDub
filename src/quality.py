"""Contextual ASR corrections and conservative, per-sentence translation checks."""

import re
from decimal import Decimal


def repair_source(text, context):
    """Resolve technical sound-alikes only with supporting words nearby."""
    local = f"{context} {text}"

    def nearby(pattern):
        return re.search(rf"\b(?:{pattern})\b", local, re.I)

    def fix(pattern, replacement):
        nonlocal text
        text = re.sub(rf"\b(?:{pattern})\b", replacement, text, flags=re.I)

    if nearby(
        r"reactors?|neutrons?|fission|fuel|boron|control rods?|reactivity|k-?effective|enrichment|void fraction|coolant|shoot pins?|cross[- ]sections?|xenon|static flux|control load present|worth of the road"
    ):
        fix(r"control road(s?)", r"control rod\1")
        fix(r"road(s?)(?= (?:is |are )?(?:fully )?inserted)", r"rod\1")
        if nearby(r"inserted|control rods?|rod worth"):
            fix(
                r"(?:insert(?:ed|ing)|insertion of|effect of) (?:the )?road(s?)",
                lambda m: re.sub("road", "rod", m[0], flags=re.I),
            )
        if nearby("control load present|static flux|control rods?|reactivity"):
            fix(r"iteration of the road", "insertion of the rod")
            fix(r"directivity effect(?= due to the insertion of the rod)", "reactivity effect")
            fix(r"worth of the road", "worth of the rod")
        fix(r"control load(?= present| worth)", "control rod")
        fix(r"rheum[- ](235|238)", r"uranium \1")
        fix(r"vulnerable absorber(s?)", r"burnable absorber\1")
        fix(r"bony water reactor|bole-morton reactor", "boiling water reactor")
        fix(r"shoot (temperature|pellets?|pins?)", r"fuel \1")
        if nearby(r"neutron[s]?|fission|cross[- ]sections?|neutronics"):
            fix(r"efficient power(?! (?:supply|plant|generation|conversion))", "fission power")
        fix(r"fissure product(s?)", r"fission product\1")
        if nearby("fissure product|fission product"):
            fix(r"by fissure", "by fission")
        if nearby("fresh fuel"):
            fix(r"nutrients(?= coming from)", "neutrons")
        if nearby("coolant|density|thermal hydraulics|hydraulic equations"):
            fix(r"time hydraulic(s?)", r"thermal hydraulic\1")
        if nearby("transport|fuel pellet"):
            fix(r"shell feeding", "self-shielding")
    if nearby("xenon|samarium|promethium|fission products?|poisoning|iodine|oscillations"):
        if nearby("xenon|samarium|fission products?|promethium|reactors?"):
            fix(r"samay[ou]m|samayon|samai[ou]m|samaion|samhain", "samarium")
        if nearby("xenon|samarium|fission products?|reactors?|poisoning") and not nearby(
            "food poisoning"
        ):
            fix(r"some ion(?! (?:beam|channel|trap|source|exchange))", "samarium")
        fix("genome(?= beta decays)", "xenon")
        fix("beta[- ]many decay", "beta minus decay")
        fix("xenonosciations|xenonunciations", "xenon oscillations")
    if nearby(
        r"self[- ]sustained oscillations|xenon|perturb the flux|nuclear reactors?"
    ) and nearby("self[- ]sustained associations"):
        fix("associations", "oscillations")
    if nearby(r"derivative|logarithm|expression"):
        fix(r"ln (?:natural gasm? of|of) ([a-z])", r"natural logarithm of \1")
    if nearby(r"coefficient|negative|positive|quantity|reactivity"):
        fix(r"sine of (the )?MTC", r"sign of \1MTC")
    if nearby(r"coupling|equations?|non-?li\w+|solver|jacobian|Newton|Krylov"):
        fix(r"block-go-staggle", "block Gauss-Seidel")
        fix(r"same implicit(?= coupling)", "semi-implicit")
        if nearby(r"non-?linear|unknown quantities"):
            fix(r"thermal reconditions", "thermal hydraulics")
        fix(r"thema-dolek(?= equations?)", "thermal hydraulic")
        fix(r"non-lier", "nonlinear")
        if nearby(r"linear system of equations or|different solvers"):
            fix(r"linear syllabic equations", "nonlinear equations")
        fix(r"JNFK|GNFK", "JFNK")
        fix(r"Newton[- ]Krilloff", "Newton-Krylov")
        fix(r"Jacobian free Newton", "Jacobian-free Newton")
        if nearby(r"(?:do not|don't|without) (?:evaluate|evaluating|forming) (?:the )?Jacobian"):
            fix(r"Jacobian 3", "Jacobian-free")
    if nearby(
        r"exercise|code|manual|CASMO|input|file|directory|card|boron|xenon|depletion|k-?effective|FPD"
    ):
        fix(r"(?:similar three|CMAID-3)(?= exercise)", "SIMULATE-3")
        fix(r"simlate", "SIMULATE")
        fix(r"sim\.imp", "sim.inp")
        fix(r"core\.ope", "COR.OPE")
        fix(r"ite[. ]bore?", "ITE.BOR")
        fix(r"ite\.k-?effective", "ITE.KEF")
        fix(r"depth\.hrs", "DEP.HRS")
        fix(r"depiction dot FPD", "DEP.FPD")
        fix(r"keffective", "k-effective")
    if nearby(r"result[s]? of simulate|analytical solution|numerical model"):
        fix(r"ethical model", "analytical model")
    # Only resolve the unit/count homophone when the stated case count
    # independently matches the initial case plus one result per hour.
    count = re.search(
        r"\b(\d+) kgs?\b.*?\b(?:start|initial) case\b.*?\b(\d+) hours?\b.*?\b(?:one|1) (?:edit|result|case) per hour\b",
        text,
        re.I,
    )
    if count and int(count[1]) == int(count[2]) + 1:
        fix(rf"{count[1]} kgs?", f"{count[1]} cases")
    if nearby(r"compulsory work|part \d+ of the course"):
        fix(r"(part \d+ of the) coup", r"\1 course")
    return text


IDENTIFIERS = {
    "JFNK": "jota efe ene ka",
    "sim.inp": "ese i eme punto i ene pe",
    "COR.OPE": "cor punto ope",
    "ITE.BOR": "i te e punto bor",
    "ITE.KEF": "i te e punto kef",
    "DEP.HRS": "dep punto hache erre ese",
    "DEP.FPD": "dep punto efe pe de",
}


def repair_target(text, source):
    for term in IDENTIFIERS:
        if term.casefold() in source.casefold():
            text = re.sub(rf"\b{re.escape(term)}\b", term, text, flags=re.I)
    rules = [
        ("control rod", "varilla(s?) de control", r"barra\1 de control"),
        ("mtcs", r"TCMs?", "MTC"),
        ("fission power", "el poder de fisión", "la potencia de fisión"),
        ("xenon oscillations", "oscilaciones xenón", "oscilaciones de xenón"),
        ("static flux", "flujo estáico", "flujo estático"),
        ("samarium", r"samarium|samari[óo]", "samario"),
        ("xenon", "xenon", "xenón"),
        (
            "thermal hydraulic",
            "ecuaciones (?:hidráulicas térmicas|térmicas hidráulicas)",
            "ecuaciones termohidráulicas",
        ),
        ("self-shielding", r"auto[- ]?escudo", "autoblindaje"),
        (
            "fuel pellet",
            r"pellets? de combustible",
            lambda m: (
                "pastillas de combustible"
                if "pellets" in m[0].lower()
                else "pastilla de combustible"
            ),
        ),
        ("semi-implicit", r"semi[- ]implícit([ao]s?)", r"semiimplícit\1"),
        (
            "jacobian-free newton-krylov",
            r"(?:método )?libre de Jacobian Newton-Krylov",
            "método de Newton-Krylov sin jacobiana explícita",
        ),
        ("jacobian-free", r"libre de Jacobian", "sin jacobiana explícita"),
        ("jacobian", r"el jacobino|(?:la )?jacobian", "la matriz jacobiana"),
        (
            "block gauss-seidel",
            r"bloque Gauss-Seidel acoplamiento",
            "acoplamiento de Gauss-Seidel por bloques",
        ),
        ("sign of the mtc", "signo de la MTC", "signo del MTC"),
        ("burnable absorbers", "absorbentes quemables", "absorbentes consumibles"),
        ("beta minus decay", "beta menos decaimiento", "desintegración beta menos"),
        (
            "control rod worth",
            "la barra de control que vale la pena estimar",
            "la estimación del valor de la barra de control",
        ),
    ]
    for key, pattern, replacement in rules:
        if key in source.casefold():
            text = re.sub(rf"\b(?:{pattern})\b", replacement, text, flags=re.I)
    return re.sub(r"\s*⁇", "", text)


def numbers(text):
    """Preserve signs, order and multiplicity. Treat equivalent decimal marks alike."""
    text = re.sub(r"\b(?:minus|menos)\s+(?=\d)", "-", text, flags=re.I).replace("−", "-")
    # A product version (e.g. SIMULATE-3) or isotope has no leading minus.
    values = re.findall(r"(?<!\w)-\s*\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?", text)
    return [Decimal(re.sub(r"\s", "", value).replace(",", ".")) for value in values]


def units(text):
    names = {
        "percent": "%",
        "per cent": "%",
        "por ciento": "%",
        "kgs": "kg",
        "kilograms": "kg",
        "kilogramos": "kg",
    }
    found = re.findall(
        r"%|\b(?:percent|per cent|por ciento|kgs?|kilograms|kilogramos|"
        r"pcm|ppm|[kmg]?wd(?:/thm)?|[kmg]?wh?|mev|kev|ev|mpa|kpa)\b",
        text.lower(),
    )
    return [names.get(unit, unit) for unit in found]


def translation_warnings(en, es):
    """Never rewrite a disputed quantity or infer the sign of an equation."""
    flags = []
    if numbers(en) != numbers(es):
        flags.append("Check numbers")
    if units(en) != units(es) or re.search(
        r"\b(?:[GM]Wd of heavy metal|kgs?\b.*\b(?:start|initial) case)\b", en, re.I
    ):
        flags.append("Check units")
    percentages = re.findall(r"(\d+(?:[.,]\d+)?)\s*(?:%|percent\b)", en, re.I)
    if len(set(percentages)) > 1 and re.search(
        r"\b(?:meaning|means|equivalent|full power)\b", en, re.I
    ):
        flags.append("Check percentage")
    negation_text = es
    # Lexical prefixes and suffixes can turn into a separate Spanish word.
    if re.search(r"\bnon[- ]?linear", en, re.I):
        negation_text = re.sub(r"\bno (?=(?:(?:es|son) )?lineal)", "", negation_text, flags=re.I)
    if re.search(r"\bjacobian[- ]free", en, re.I):
        negation_text = re.sub(r"\bsin (?=jacobiana)", "", negation_text, flags=re.I)
    negative = re.search(
        r"\b(?:no|not|never|without|cannot|nothing|none|nobody|unchanged|disregard)\b|n['’]t\b",
        en,
        re.I,
    )
    if bool(negative) != bool(
        re.search(
            r"\b(?:no|sin|nunca|tampoco|nadie|nada|ningun[oa]?|ningún|jamás)\b", negation_text, re.I
        )
    ):
        flags.append("Check negation")
    if re.search(
        r"\bk-?effective\b.*\b(?:below|less than) (?:zero|0\b)|\bdeeply cyclical\b.*\bk-?effective",
        en,
        re.I,
    ):
        flags.append("Check formula")
    if re.search(r"\bproduct\b.*\bmicroscopic cross[- ]section\b", en, re.I):
        flags.append("Check scale")
    for key, target in [
        (r"non[- ]?linear", r"no (?:(?:es|son) )?lineal"),
        ("macroscopic", "macroscópic"),
        ("microscopic", "microscópic"),
        ("samarium", "samario"),
        ("xenon", "xenón"),
        ("natural logarithm", "logaritmo natural"),
        ("fission", "fisión"),
        ("reverse", r"invert|invier|revert|revier|cambi|invers"),
        ("control rods?", r"barras? de control"),
    ]:
        if re.search(rf"\b{key}\b", en, re.I) and not re.search(target, es, re.I):
            flags.append("Check technical term")
            break
    for key in (*IDENTIFIERS, "SIMULATE-3", "CASMO-4", "MTC"):
        if key.casefold() in en.casefold() and key.casefold() not in es.casefold():
            flags.append("Check identifier")
            break
    return flags
