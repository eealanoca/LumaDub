"""Group speech at pauses and punctuation for offline English-to-Spanish translation."""

import storage
import re, csv, json, math
from core import MODELS, report, writejson


def segment(words):
    # Minimize the total cost of breaks without splitting a word.
    def group_words(ws):
        n = len(ws)
        cost = [0.0] + [math.inf] * n
        before = [0] * (n + 1)
        for j in range(1, n + 1):
            a, b, w, c = ws[j - 1]
            pause = ws[j][0] - b if j < n else 10.0
            connector = j < n and ws[j][2].strip().lower() in (
                "which",
                "but",
                "and",
                "because",
                "so",
                "then",
                "when",
                "if",
                "where",
                "that",
                "whereas",
                "or",
                "while",
                "for",
                "with",
            )
            end = bool(re.search(r'[.?!]["”]?$', w))
            comma = w.endswith((",", ":", ";"))
            split = (
                0
                if end or pause > 1.2
                else (1.6 if comma else (3 if connector else 6)) - min(1.5, 2 * pause)
            )
            letters = 0
            for i in range(j - 1, -1, -1):
                letters += len(ws[i][2])
                dur = b - ws[i][0]
                if i < j - 1 and (letters > 207 or dur > 16):
                    break
                weight = 1.4 + ((dur - 8) / 5) ** 2 + max(0, 3 - dur) ** 2 * 0.55
                k = cost[i] + weight + split
                if k < cost[j]:
                    cost[j] = k
                    before[j] = i
        out = []
        while n:
            i = before[n]
            out.append(ws[i:n])
            n = i
        yield from reversed(out)

    block = []
    for w in words:
        if block and w[0] - block[-1][1] >= 1.65:
            yield from group_words(block)
            block = []
        block.append(w)
    if block:
        yield from group_words(block)


def substitute(s, entries):
    for a, b in entries:
        s = re.sub(r"\b(?:" + a + r")\b", b, s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


def uncertain(group):
    confidence = [p for _, _, w, p in group if any(c.isalnum() for c in w)]
    if len(confidence) < 2:
        return False
    average = sum(confidence) / len(confidence)
    return average < 0.48 or (average < 0.68 and sum(p < 0.45 for p in confidence) >= 3)


def check_language(video, groups, duration_s, threads):
    """Check ambiguous passages using the recording itself."""
    windows = []
    for i, g in enumerate(groups):
        if not uncertain(g):
            continue
        a, b = g[0][0], g[-1][1]
        if windows and a - windows[-1][1] <= 3 and b - windows[-1][0] <= 23:
            windows[-1][1] = b
            windows[-1][2].append(i)
        else:
            windows.append([a, b, [i]])
    if not windows:
        return set()
    import subprocess
    import numpy as np
    from faster_whisper import WhisperModel
    from core import FF

    detector = WhisperModel(
        str(MODELS / "multi"),
        device="cpu",
        compute_type="int8",
        cpu_threads=min(3, threads),
        local_files_only=True,
    )
    changes = set()
    for j, (a, b, indices) in enumerate(windows):
        start = max(0, a - 0.45)
        i = indices[-1] + 1
        end = min(duration_s, max(b + 0.8, a + 7.4), groups[i][0][0] if i < len(groups) else duration_s)
        cmd = FF + [
            "-ss",
            str(start),
            "-i",
            video,
            "-t",
            str(end - start),
            "-vn",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-f",
            "f32le",
            "-",
        ]
        audio = np.frombuffer(subprocess.check_output(cmd), dtype="<f4")
        if len(audio) >= 16000:
            detected, prob, options = detector.detect_language(audio=audio)
            if detected != "en" and prob >= 0.25 and dict(options).get("en", 0) < 0.2:
                changes.update(indices)
        report("Checking language", j + 1, len(windows))
    return changes


def prepare(s, context=""):
    local = context + " " + s
    # Context-sensitive recognition fixes protect genuine references
    # to fusion and electrons.
    if re.search(r"\b(?:k[- ]?eff\w*|neutrons?|prompt|delayed?|fission|scattering)\b", s, re.I):
        s = substitute(
            s,
            [
                (r"efficient (source|spectr\w+|reaction|power)", r"fission \1"),
                (r"(prompt|delayed) fusion neutrons", r"\1 fission neutrons"),
                (r"angular (?:electron|newton) flux", "angular neutron flux"),
                (r"(?:neutral|nutrient) interactions", "neutron interactions"),
                (r"neutrons produced by efficient", "neutrons produced by fission"),
            ],
        )
    if re.search(r"neutron|absorption|cross[- ]section", s, re.I):
        s = substitute(s, [(r"renium[- ]238", "uranium 238")])
    # Nearby phrases help disambiguate homophones.
    if re.search(
        r"\b(?:lattice|assembly|fuel|cladding|pellets?|neutrons?|enrichments?|fission|beta|reactors?|coolant|burn[- ]?up|cross[- ]sections?)\b",
        local,
        re.I,
    ):
        s = substitute(
            s,
            [
                (r"(?:shoot|chute|shoe|shoal|tool|shield) pin(s?)", r"fuel rod\1"),
                (r"pencil calculations", "pin cell calculations"),
                (r"rectities calculations", "reactor physics calculations"),
                (r"cracker source of delay in the trans", "precursors of delayed neutrons"),
                (r"(?:in )?muting format", "in multi-group format"),
                (r"xenon (and|or) (?:some ion|samayon)", r"xenon \1 samarium"),
                (r"prompt and delay the patient soft term", "prompt and delayed fission source term"),
                (r"prompt-only source term", "prompt fission source term"),
                (r"pin-free path(s?)", r"mean free path\1"),
                (r"thermal hololics|thermohyrolyx|thermohydrolics", "thermal hydraulics"),
            ],
        )
    if re.search(r"\b(?:conduction|heat transfer|heat flux|conductivity)\b", local, re.I):
        s = substitute(
            s,
            [
                (r"(?:a )?few years of condition", "Fourier's law of heat conduction"),
                (r"peak slope of conduction", "law of heat conduction"),
            ],
        )
    if re.search(r"\b(?:Lagrangian|Eulerian|fluid|boundaries)\b", local, re.I):
        s = substitute(s, [(r"language and approach", "Lagrangian approach")])
    s = substitute(
        s,
        [
            (
                "datamistic rectomodeling|datamistic ractor modeling|deterministic rectomodeling",
                "deterministic reactor modeling",
            ),
            ("detemistic|datamistic", "deterministic"),
            ("angular conflicts|angular return flux|angular neutral flux", "angular neutron flux"),
            (r"thermo[- ]?hydrolics|thermohydrolics|thermohydraulics", "thermal hydraulics"),
            (
                r"method of (?:cohesion|quotient|quot?ion|collision of) probabilit(?:y|ies)",
                "method of collision probabilities",
            ),
            (r"self[- ]casual instance term", "self-scattering source term"),
            (
                r"energy (?:beams|books)(?=,? (?:for which|to describe|and calculate|instead of))",
                "energy bins",
            ),
            (r"president's integral(s?)", r"resonance integral\1"),
            (r"edifusion theory", "diffusion theory"),
            (
                r"chronic awesome scheme|chronic or some scheme|krant(?:nikoff|enkorsum) scheme|krank[- ]nicholsan scheme",
                "Crank-Nicolson scheme",
            ),
            (r"euler 4\.1 scheme", "Euler forward scheme"),
            (r"partial water reactor", "pressurized water reactor"),
            (
                r"(?:clothing|cladding) temperature of the fuel rod",
                "temperature of the fuel rod cladding",
            ),
            (r"meso scales", "mesoscopic scales"),
            (r"double log scale", "logarithmic scale on both axes"),
            (r"mean-free path", "mean free path"),
            (r"make a small drain here", "make a small drawing here"),
            (r"the rule point of this rule methodology", "the main objective of this methodology"),
            (r"the rule point", "the whole point"),
            (r"inte(?:r)?gral differential form", "integro-differential form"),
            (r"pencil calculations?(?= and lattice)", "pin cell calculations"),
            (r"computational (?:field|fluids?) dynamics", "computational fluid dynamics"),
            (r"(?:heat collection|heat connection) equation", "heat conduction equation"),
            (r"(?:Nagy|Navier)[- ]Stokes equations", "Navier-Stokes equations"),
            (r"(?:neutral|neutralic|neutralics) transport equation", "neutron transport equation"),
            (r"delayed? in trans|DNA neutrons(?= contributions)", "delayed neutrons"),
            (r"preserve (?:these )?fraction rates", "preserve reaction rates"),
            (r"cross[- ]section co[- ]?lensation", "cross-section condensation"),
            (r"effective (?:education|modification) factor", "effective multiplication factor"),
            (r"kfft|k[- ]?effect t", "k-effective"),
            (r"pin[- ]cell(s?)", r"pin cell\1"),
            (
                r"balanced equations?",
                lambda m: "balance equations" if m[0].endswith("s") else "balance equation",
            ),
            (r"(?:lattice|cell) and assembly level", "cell and fuel assembly level"),
            (r"MATLAB grader", "MATLAB Grader"),
            (r"simulate activities", "SIMULATE exercises"),
            (r"hetero[- ]?reities", "heterogeneities"),
            (
                "front command density vector|neutron (common|command) density vector|neutron-(carnicity|calorality) vector",
                "neutron current density vector",
            ),
            ("live water reactor", "light water reactor"),
            ("field assembl(y|ies)", r"fuel assembl\1"),
            ("final differences", "finite differences"),
            ("dismounty factor", "discontinuity factor"),
            ("six labels of that node", "six neighboring nodes"),
            ("the spac(e|ial) derivative", "the spatial derivative"),
            ("(?:kilo of|kilof|kiloft|closed|critical officer) (?:subspace|space)", "Krylov subspace"),
            ("GM[- ]RES", "GMRES"),
            ("predator-corrector", "predictor-corrector"),
            (
                "Kranti-Korov sub-scheme|Crank[- ](?:Nidlsson|Nicholson|Nicolson) scheme",
                "Crank-Nicolson scheme",
            ),
            ("delay in trans|delay neutrons", "delayed neutrons"),
            ("front neutrons", "prompt neutrons"),
            ("relativity change", "reactivity change"),
            ("soft channel", "subchannel"),
            ("thema hadricks|thermohydrolyx", "thermal hydraulics"),
            ("fuel pin(s?)", r"fuel rod\1"),
            ("free dynamics", "fluid dynamics"),
            ("match size", "mesh size"),
            ("simulate (?:three|3)", "SIMULATE-3"),
            (r"casmo[- ]?(?:four|4)", "CASMO-4"),
            ("casmo", "CASMO"),
            ("pressuri[sz]ed water reactor", "pressurized water reactor"),
            ("burning water reactor", "boiling water reactor"),
            ("burner point(s?)", r"burnup point\1"),
            ("Schumann assembly", "fuel assembly"),
            ("few lattice level", "fuel lattice level"),
            ("perusale|perusall", "Perusall"),
            ("CAS[. ]?imp|cast[.]imp|CASINP|CAS[. ]inp", "cas.inp"),
            ("CAS[. ]out|cast[. ]out", "cas.out"),
            ("CAS[. ]cacs", "cas.cax"),
            ("castle 4|cas4 4", "CASMO-4"),
            ("PWR (?:full|tool) depletion", "PWR fuel depletion"),
            ("mobilex|mobaxterm", "MobaXterm"),
            ("microgroup pencil", "microgroup pin cell"),
            ("min-free path", "mean free path"),
            ("energy books", "energy groups"),
            ("control routes|control roles", "control rods"),
            ("the meritor density|the monitor density", "the moderator density"),
            ("discrete ordinate method", "discrete ordinates method"),
            ("neutron[- ]clonicity", "neutron current density"),
            ("fixed law|fix law|ficks law", "Fick's law"),
            ("angulano term flux|angular non[- ]flux", "angular neutron flux"),
            ("right-onset-level equation", "right-hand side of the equation"),
            ("untractable", "intractable"),
            ("burn[- ]ups", "burnup levels"),
            ("core-wise solution", "solution for the entire core"),
            ("there are two cpu demanding", "they require too much computing power"),
            ("(?:so,? ){2,}", "So "),
            ("(?:you know,? ){2,}", ""),
            (r"([\w-]+(?: [\w-]+){1,6})(?:,? \1){2,}", r"\1"),
        ],
    )
    s = re.sub(r"^(?:Well, |So,? |Okay, so |Right, so )(?=.{20})", "", s)
    return s[:1].upper() + s[1:]


def terms(es, en):
    # Apply specialized replacements only when supported by the original.
    text = en.casefold()
    rules = [
        ("fission", r"fuente eficiente", "fuente de fisión"),
        ("neutron", r"(?:flujo de electrones|flujo de newton|flujo neutral)", "flujo neutrónico"),
        ("neutron", r"interacciones (?:neutrales|de nutrientes)", "interacciones neutrónicas"),
        ("neutronics", r"(?:la )?física de (?:los )?neutrones", "la neutrónica"),
        (
            "fuel rod",
            r"(?:alfiler|pasador|pin|varilla|barra)(?:es|s)? de combustible",
            lambda m: (
                "barras de combustible"
                if m[0].casefold().endswith("s de combustible")
                else "barra de combustible"
            ),
        ),
        (
            "pin cell",
            r"c[eé]lul[ao]s? de (?:alfiler|pasador|pin)|celda de (?:alfiler|pasador|pin)",
            "celda de una barra",
        ),
        ("lattice", r"celosía(?:s)? de combustible", "red de combustible"),
        (
            "assembly",
            r"nivel (?:celular|de celdas?) y (?:de )?(?:montaje|ensamblaje)",
            "nivel de celda y de elemento combustible",
        ),
        ("cross", r"secciones transversal|secciones cruzada", "secciones eficaces"),
        ("scattering", r"esparcimiento", "dispersión"),
        (
            "balance",
            r"ecuaciones (?:macroscópicas )?de equilibrio",
            lambda m: m[0].replace("equilibrio", "balance"),
        ),
        ("balance", r"ecuación de equilibrio", "ecuación de balance"),
        ("momentum", r"impulso lineal|momento lineal|impulso", "cantidad de movimiento"),
        ("energy dependence", r"dependencia energética", "dependencia de la energía"),
        ("thermal hydraulics", r"hidráulica térmica|termo[- ]?hidráulic[ao]s?", "termohidráulica"),
        (
            "eigenvalue",
            r"valor(?:es)? característicos?",
            lambda m: "valores propios" if "valores" in m[0].lower() else "valor propio",
        ),
        ("pin cell", r"c[eé]lulas? de l[áa]piz|celdas? de l[áa]piz", "celda de una barra"),
        ("energy bin", r"(?:cajas|contenedores|depósitos|cubos) de energía", "intervalos de energía"),
        (
            "computational fluid dynamics",
            r"dinámica (?:del fluido|de (?:los )?fluidos) computacional",
            "dinámica de fluidos computacional",
        ),
        ("fuel rod", r"rodajas?", lambda m: "secciones" if m[0].endswith("s") else "sección"),
        ("mesoscopic", r"escamas? mesoscópicas?", "escalas mesoscópicas"),
        ("pin cell", r"celdas? de pin", "celda de barra"),
        ("prompt fission", r"fisión (?:rápida|pronta)", "fisión inmediata"),
        ("prompt fission", r"término de (?:origen|fuente) de fisión", "término fuente de fisión"),
        ("prompt", r"ambos neutrones y neutrones retardados", "neutrones inmediatos y retardados"),
        (
            "mean free path",
            r"(?:corto )?camino sin media|trayectoria libre media",
            "camino libre medio",
        ),
        ("reactor physics", r"física del reactor", "física de reactores"),
        ("pin cell", r"cálculo(s?) de (?:lápiz|celda de alfiler)", r"cálculo\1 de celda de barra"),
        ("fission", r"fision", "fisión"),
        ("derivation", r"desviación", "deducción"),
        (
            "computational fluid dynamics",
            r"dinámica de fluido computacional",
            "dinámica de fluidos computacional",
        ),
        ("quizzes", r"exámenes|pruebas", "cuestionarios"),
        (
            "matlab grader",
            r"(?:el )?(?:grador[a]?|grado|calificador|graduador) (?:de )?matlab|matlab (?:grador[a]?|calificador|graduador)",
            "MATLAB Grader",
        ),
    ]
    if re.search(r"\b(?:cell|cells)\b", text) and re.search(
        r"\b(?:fuel|pin|neutron|lattice|reactor)\b", text
    ):
        es = substitute(
            es,
            [
                (
                    r"nivel de células? y (?:de )?(?:montaje|ensamblaje) de combustible",
                    "nivel de celda y de elemento combustible",
                ),
                (r"célula(s?)", r"celda\1"),
            ],
        )
    if "enrichment" in text and re.search(r"\bpins?\b", text):
        es = substitute(es, [(r"(?:los )?alfileres", "las barras de combustible")])
    if "fuel rod" in text:
        es = substitute(
            es,
            [
                (r"(?:los )?(?:alfileres|pasadores) de combustible", "las barras de combustible"),
                (r"(?:el )?(?:alfiler|pasador) de combustible", "la barra de combustible"),
                (r"de la la barra", "de la barra"),
            ],
        )
    if "fission" in text and not re.search(r"\bfusion\b", text):
        es = substitute(es, [(r"fusión", "fisión")])
    if re.search(r"\bfuel pins?\b", text):
        text += " fuel rod"
    es = substitute(es, [(pattern, value) for key, pattern, value in rules if key in text])
    if re.search(r"\bburn(?:[- ]?up|er point)", en, re.I):
        es = substitute(
            es,
            [
                (
                    r"puntos? (?:quemador(?:es)?|de (?:burn[- ]?up|quemaduras?|quema))",
                    lambda m: ("puntos" if m[0].lower().startswith("puntos") else "punto")
                    + " de quemado",
                ),
                (
                    r"(?:la |el |una |un )?(?:quema|quemadura|incendio|quemada|burn[- ]?up)(?: real)?",
                    "el grado de quemado",
                ),
                (r"grado de el grado de quemado", "grado de quemado"),
                (r"de el grado de quemado", "del grado de quemado"),
                (r"cálculos? del grado de quemado", lambda m: m[0].split()[0] + " de quemado"),
            ],
        )
    if re.search(r"\bfuel assembl", en, re.I):
        es = substitute(
            es,
            [
                (r"(?:montaje|conjunto|ensamblaje|ensamble) de combustible", "elemento combustible"),
                (
                    r"(?:montajes|conjuntos|ensamblajes|ensambles) de combustible",
                    "elementos combustibles",
                ),
            ],
        )
    if "history variabl" in en.lower():
        es = substitute(
            es, [(r"variable(s?) (?:de (?:la )?historia|históricas?)", r"variable\1 de historial")]
        )
    if "reactor" in en.lower():
        es = substitute(
            es,
            [
                (
                    r"reactor(es)? de agua (?:presurizad[ao]s?|a presión)",
                    r"reactor\1 de agua a presión",
                ),
                (r"reactor(es)? de agua hirviendo", r"reactor\1 de agua en ebullición"),
            ],
        )
    if "lattice" in en.lower() and not re.search("cálculo|código", es, re.I):
        es = substitute(es, [(r"celosía", "celda")])
    if "control rod" in en.lower():
        es = substitute(es, [(r"(?:varillas|rutas) de control", "barras de control")])
    if "void fraction" in en.lower():
        es = substitute(es, [(r"fracción (?:vacía|de huecos|de vacíos)", "fracción de vacío")])
    if re.search(r"\bCASMO", en, re.I):
        es = substitute(es, [(r"CASMO ?- ?4|CASMO ?4", "CASMO-4")])
    if "cladding" in en.lower():
        es = substitute(
            es,
            [
                (r"(?:el )?revestimiento", "la vaina"),
                ("de la la vaina", "de la vaina"),
                ("del la vaina", "de la vaina"),
            ],
        )
    if "guide tube" in en.lower():
        es = substitute(es, [(r"tubo(s?) (?:de )?guías?", r"tubo\1 guía")])
    if "burnable" in en.lower():
        es = substitute(
            es, [(r"veneno(s?) (?:quemable|combustible|consumible)s?", r"absorbente\1 consumible\1")]
        )
    if "pin pitch" in en.lower():
        es = substitute(es, [(r"paso (?:del|de la) (?:pasador|alfiler|pin|clavija)", "paso de la red")])
    if re.search(r"\b(?:nuclear|fuel|CASMO|reactor)\b", en, re.I):
        es = substitute(
            es,
            [
                (r"agotamiento del combustible", "quemado del combustible"),
                (r"cálculo(s?) de agotamiento", r"cálculo\1 de quemado"),
            ],
        )
    return es


def correct(es, en):
    es = terms(es, en)
    s = substitute(
        es,
        [
            (r"secci(o|ó)n (?:transversal|cruzada|de choque)", "sección eficaz"),
            (r"secciones (?:transversales|cruzadas|de choque)", "secciones eficaces"),
            (
                r"c(á|a)lculo(s?) (?:central(?:es)?|básicos?|de (?:la )?base|de (?:los )?núcleos?|principales?|del corazón)",
                r"cálculo\2 del núcleo",
            ),
            (
                r"cálculo(s?) (?:de |del |de la )(?:celosía|retícula|retículo|malla|látice|red|enrejado|rejilla)",
                r"cálculo\1 de celda",
            ),
            (
                r"código(s?) (?:de |del |de la )(?:retícula|red|celosía|retículo|enrejado)",
                r"código\1 de celda",
            ),
            (
                r"flujo (?:de neutrones (?:escalares|escalar)|escalar de neutrones)",
                "flujo neutrónico escalar",
            ),
            (
                r"flujo (?:de neutrones angulares|angular de neutrones|de neutrones angular)",
                "flujo neutrónico angular",
            ),
            (r"corriente de neutrones", "corriente neutrónica"),
            ("multigrupo[s]?", "multigrupo"),
            (r"armónic[ao]s esféric[ao]s", "armónicos esféricos"),
            ("ordenadas discretas", "ordenadas discretas"),
            ("estado (?:constante|estable)", "estado estacionario"),
            ("ecuación de balanceo", "ecuación de balance"),
            ("gradiente de flujo", "gradiente del flujo"),
            (
                ("discriminar", "discretizar")
                if "discretiz" in en.lower()
                else ("discretizar", "discretizar")
            ),
            ("método de coordenadas discretas", "método de ordenadas discretas"),
            ("método armónico esférico", "método de armónicos esféricos"),
            ("transmisión web", "videoclase"),
            ("niveles de burnup", "grados de quemado"),
            (
                "modelación de reactores deterministas|modelo determinista del reactor|modelado de reactores deterministas",
                "modelado determinista de reactores",
            ),
            ("(?:vamos a ir|iremos) a través de", "repasaremos"),
            ("vamos a ir a través", "repasaremos"),
            ("pequeñas conferencias", "explicaciones breves"),
            ("(?:código|solucionador) de (?:celosía|rejilla|retícula)", "código de celda"),
            ("la ley fija", "la ley de Fick") if "fick" in en.lower() else ("Fick", "Fick"),
            ("la semana que viene y la semana después", "las dos próximas semanas"),
            (
                ("neutrones (?:de aviso|rápidos|prontos|instantáneos)", "neutrones inmediatos")
                if "prompt neutron" in en.lower()
                else ("neutrones inmediatos", "neutrones inmediatos")
            ),
            ("neutrones retrasados", "neutrones retardados"),
            ("diferencias finales", "diferencias finitas"),
            ("subespacio de (?:krylov|krilov)", "subespacio de Krylov"),
            ("Crank[- ]Nicholson", "Crank-Nicolson"),
            (
                ("coeficiente de difusividad", "coeficiente de difusión")
                if "diffusion coefficient" in en.lower()
                else ("difusividad", "difusividad")
            ),
            ("hoy en día el plan", "El plan de hoy"),
            ("después de que vamos a", "después vamos a"),
            ("lo lejos que vamos", "hasta dónde llegamos"),
            ("condiciones (?:de límite|fronterizas|de frontera)", "condiciones de contorno"),
            ("ensamblajes de combustible|conjuntos de combustible", "elementos combustibles"),
            (
                ("(?:simula(?:r)?|simulate) ?-? ?(?:tres|3)", "SIMULATE-3")
                if "SIMULATE-3" in en
                else ("SIMULATE-3", "SIMULATE-3")
            ),
            ("función de densidad de fase", "función indicadora de fase"),
            ("flujo de burbuja", "flujo de burbujas"),
            ("termo hidráulica|hidráulica térmica", "termohidráulica"),
            ("números propios", "valores propios"),
            ("cuestionarios de preguntas", "cuestionarios"),
            ("webcast", "video"),
            ("segundo segundo paso", "segundo paso"),
            ("este capítulo es un trozo grande", "este capítulo es extenso"),
            (
                "(?:fui a |voy a )?pasar por este capítulo juntos",
                "vamos a repasar juntos este capítulo",
            ),
            ("vamos a pasar por el capítulo", "vamos a repasar el capítulo"),
            ("pasar por el capítulo", "repasar el capítulo"),
            ("el plan es que vamos a", "vamos a"),
            ("está bien, así que", "bien,"),
            ("de acuerdo, así que", "bien,"),
            ("muy bien, así que", "bien,"),
            ("o[kK](?:ay)?", "bien"),
            (r"(\w+(?: \w+){1,5})(?:,? \1){2,}", r"\1"),
        ],
    )
    s = re.sub(r"^(?:Así que,? |Entonces,? |Por lo tanto,? |Así pues,? )(?=.{45})", "", s, flags=re.I)
    # Avoid literal translations of common spoken expressions.
    s = substitute(
        s,
        [
            ("código de celda industrial", "código de celda de uso industrial"),
            ("antes de que me gustaría", "Antes de eso, me gustaría"),
            ("terminar un poco de algunas cosas", "cerrar algunos temas"),
            ("las cosas sobre lo que hablamos", "los temas de los que hablamos"),
            (
                "algunos temas sobre lo que hablamos la última vez",
                "algunos temas que comentamos la vez pasada",
            ),
            ("fuimos a través de", "repasamos"),
            ("eso fue un resumen que hicimos en el cálculo de celda", "repasamos el cálculo de celda"),
            ("cálculo de celda, los métodos", "cálculo de celda y los métodos"),
            ("y los métodos implementados como en", "y los métodos utilizados, por ejemplo, en"),
            ("todos los diferentes pasos", "todos los pasos"),
        ],
    )
    s = re.sub(
        r"^(Usted va a hacer|Usted va a realizar) (?:algunos )?cálculos\b", "Van a hacer cálculos", s
    )
    s = re.sub(r"(?<=\w) y hoy vamos a\b", ". Hoy vamos a", s, flags=re.I)
    s = re.sub(r"\. ([a-záéíóúüñ])", lambda m: m[0].upper(), s)
    s = s.replace(" ,", ",").replace(" .", ".").strip(" ,;–-")
    if s and s[-1] not in ".?!":
        s += "."
    return s[:1].upper() + s[1:]


def sentences(text, context=""):
    """Translate one sentence at a time and preserve the full segment for timing and speech."""
    parts = []
    start = 0
    for split in re.finditer(r'(?<=[.!?])\s+(?=["“(]?[A-Z0-9])', text):
        phrase = text[start : split.start()].strip()
        if re.search(r"\b(?:[A-Z]|Mr|Mrs|Ms|Dr|Prof|Fig|Eq|No|e\.g|i\.e|vs)\.$", phrase):
            continue
        if phrase:
            parts.append(phrase)
        start = split.end()
    remainder = text[start:].strip()
    if remainder:
        parts.append(remainder)
    return [prepare(x, context or text) or x for x in parts]


def translate(groups, base, threads=3, changes=()):
    import sentencepiece as spm
    import ctranslate2 as ct

    model_dir = MODELS / "translation"
    model = None
    cache = storage.compatible_path(base, "translations.json", "traducciones.json")
    data = json.loads(cache.read_text()) if cache.exists() else {}
    originals = ["".join(w[2] for w in g).strip() for g in groups]
    discover = [
        sentences(en, " ".join(originals[max(0, i - 1) : i + 2])) for i, en in enumerate(originals)
    ]
    for i in range(0, len(groups), 24):
        block = list(
            dict.fromkeys(
                s for segment_data in discover[i : i + 24] for s in segment_data if not data.get(s)
            )
        )
        if block:
            if model is None:
                enc, dec = [
                    spm.SentencePieceProcessor(model_file=str(model_dir / f))
                    for f in ("source.spm", "target.spm")
                ]
                model = ct.Translator(
                    str(model_dir), device="cpu", compute_type="int8", intra_threads=threads
                )
            toks = [enc.encode(s, out_type=str) + ["</s>"] for s in block]
            res = model.translate_batch(
                toks, beam_size=4, no_repeat_ngram_size=4, max_decoding_length=145
            )
            for en, r in zip(block, res):
                data[en] = dec.decode(r.hypotheses[0])
            writejson(cache, data)
        report("Translating", min(i + 24, len(discover)), len(discover))
    rows = []
    for i, (g, parts) in enumerate(zip(groups, discover)):
        a, b = g[0][0], g[-1][1]
        texts = [correct(data.get(x, ""), x) for x in parts]
        if not texts or not all(texts) or b <= a:
            raise ValueError(f"Incomplete translation at {a:.2f} s.")
        en = " ".join(parts)
        es = " ".join(texts)
        flags = [w.strip() for _, _, w, c in g if c < 0.44 and len(w.strip()) > 2]
        if i in changes:
            flags.insert(0, "Possible language switch")
        elif uncertain(g):
            flags.insert(0, "Uncertain speech")
        if (
            re.search(r"\bmicro[- ]?flux\b", en, re.I)
            and re.search(r"\b(?:leakage|macro[- ]?flux)\b", en, re.I)
            or re.search(r"\bmicroscopic scales\b.*\bmicroscopic scales\b", en, re.I)
        ):
            flags.append("Check scale")
        if re.search(r"\bfusion\b", en, re.I) and re.search(
            r"\b(?:fission|reactor|neutrons?|k-eff\w*)\b", en, re.I
        ):
            flags.append("Fission / fusion")
        if set(re.findall(r"\d+", en)) - set(re.findall(r"\d+", es)):
            flags.insert(0, "Check numbers")
        if len(es) > 21 * (b - a) + 10:
            flags.append("Pace")
        if any(len(y) > 1.85 * len(x) + 10 or len(y) < len(x) * 0.48 for x, y in zip(parts, texts)):
            flags.append("Length")
        if re.search(r"\b(the|and|that|this|you|are|what|have)\b", es, re.I):
            flags.append("Language")
        rows.append([a, b, es, "".join(w[2] for w in g).strip(), ", ".join(dict.fromkeys(flags))])
    if not rows:
        raise ValueError("No speech detected. Check the English audio track.")
    return rows


def save(rows, p):
    tmp = p.with_suffix(".tsv.part")
    with tmp.open("w", newline="", encoding="utf8") as f:
        table = csv.writer(f, delimiter="\t")
        table.writerow(["start_s", "end_s", "spanish", "original", "review"])
        table.writerows(rows)
    tmp.replace(p)
