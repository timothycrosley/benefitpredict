"""Build small, original landscape headers from simple vector drawings.

Run python scripts/state_art.py to regenerate. Each page loads one local SVG.
Washington has its own waterfront illustration in site/wa/king/sound.svg.
"""

from pathlib import Path
from random import Random

# Landform, foreground, local details, color of the setting sun.
SCENES = {
    "AK": "glacier spruce whale ice",
    "AL": "delta cypress skiff gold",
    "AR": "bluff oak canoe peach",
    "AZ": "mesa saguaro butte coral",
    "CA": "coast redwood surf gold",
    "CO": "alpine aspen pines gold",
    "CT": "sound oak sail rose",
    "DC": "river blossom rowhouses rose",
    "DE": "dunes reeds beacon peach",
    "FL": "keys palms heron coral",
    "GA": "ridge peach orchard peach",
    "HI": "island palms surf coral",
    "IA": "fields corn silo gold",
    "ID": "alpine spruce river ice",
    "IL": "lake oak city gold",
    "IN": "fields oak bridge peach",
    "KS": "prairie sunflower mill gold",
    "KY": "ridge oak pasture peach",
    "LA": "delta cypress egret coral",
    "MA": "sound reeds beacon rose",
    "MD": "bay oak crabber gold",
    "ME": "coast spruce beacon coral",
    "MI": "dunes spruce sail ice",
    "MN": "lake spruce canoe rose",
    "MO": "bluff oak steamer gold",
    "MS": "river cypress steamer peach",
    "MT": "glacier spruce river gold",
    "NC": "ridge spruce overlook ice",
    "ND": "badlands grass bison gold",
    "NE": "prairie corn silo peach",
    "NH": "alpine maple bridge coral",
    "NJ": "dunes grass pier rose",
    "NM": "mesa yucca balloon peach",
    "NV": "basin yucca butte gold",
    "NY": "river maple city peach",
    "OH": "lake maple beacon gold",
    "OK": "prairie grass mill coral",
    "OR": "coast spruce stacks peach",
    "PA": "ridge maple silo gold",
    "RI": "bay reeds sail coral",
    "SC": "delta palms sail rose",
    "SD": "badlands grass butte peach",
    "TN": "ridge maple overlook rose",
    "TX": "prairie cactus mill peach",
    "UT": "mesa juniper arch coral",
    "VA": "ridge blossom pasture gold",
    "VT": "ridge maple bridge coral",
    "WI": "lake spruce silo peach",
    "WV": "ridge spruce bridge gold",
    "WY": "alpine grass bison peach",
}

# Local origin at the base of each motif. Inherit ink from the layer.
SHAPES = {
    "spruce": '<path d="M0-92l-13 40 7-4-15 30 10-4-16 27h24V0h6v-3h24L11-30l10 4L6-56l7 4z"/>',
    "redwood": '<path d="M0-151l-11 44 5-2-13 35 10-3-15 32 11-2-17 28 26-4V0h8v-23l26 4-17-28 11 2-15-32 10 3-13-35 5 2z"/>',
    "oak": '<path d="M-4 0l1-25-12-16 15 12 12-17-9 21L5 0z"/><circle cy="-60" r="22"/><circle cy="-50" cx="-17" r="16"/><circle cy="-49" cx="19" r="18"/>',
    "aspen": '<ellipse cy="-56" rx="15" ry="44"/><path d="M-2 0v-33h4V0z"/>',
    "cypress": '<path d="M-11 0Q-2-3-3-39l-19-22L0-46l25-22L3-39Q1-4 11 0zM-35-45v-20h3zm44-18l4 31 3-35zm13 5 5 18v-22z"/><ellipse cy="-70" rx="35" ry="14"/><ellipse cx="-21" cy="-62" rx="23" ry="9"/><ellipse cx="27" cy="-64" rx="20" ry="9"/>',
    "palms": '<path d="M-5 0q19-57 2-101Q21-74 6 0zM0-98q-34 4-41 27 5-35 38-32-24-8-44 1 12-23 47-6-9-21-23-22 23-3 28 21 28-19 47 5-21-7-43 2 31-4 37 25-23-20-40-20 20 17 13 39-4-23-19-40z"/>',
    "saguaro": '<path d="M0 0v-99m0 74q-20 0-20-15v-23M0-45q20 0 20-15v-15" fill="none" stroke="currentColor" stroke-width="11" stroke-linecap="round"/>',
    "cactus": '<ellipse cy="-22" rx="11" ry="24"/><ellipse cx="13" cy="-41" rx="9" ry="16" transform="rotate(26 13 -41)"/><ellipse cx="-12" cy="-34" rx="8" ry="13" transform="rotate(-29 -12 -34)"/>',
    "yucca": '<path d="M-4 0l3-33-22-32 20 19-3-37 8 30 10-24-5 30 23-20L5-31 4 0z"/>',
    "grass": '<path d="M0 0q-2-16-15-25L-4-12l-6-27L1-14q3-24 11-32L5-12l14-14L5 0z"/>',
    "reeds": '<use href="#grass"/><path d="M0 0l-4-54m8 50 9-36" stroke="currentColor" stroke-width="2"/><path d="M-4-54l-1-10m18 24 3-11" stroke="currentColor" stroke-width="5" stroke-linecap="round"/>',
    "corn": '<path d="M-1 0v-52h3V0M0-22q-4-20-19-12 14 0 19 20m0-3q5-20 18-19L0-10M1-48l-7-10 7 6 6-9z"/>',
    "sunflower": '<use href="#corn"/><g transform="translate(0 -52)" fill="#ffca69">'
    + "".join(
        f'<ellipse transform="rotate({i * 30})" cy="-13" rx="4.5" ry="9"/>'
        for i in range(12)
    )
    + '</g><circle cy="-52" r="10"/>',
    "beacon": '<path d="M-12 0l6-64H7l6 64" fill="#fff8df"/><path d="M-10-28h20l-2-12H-8zm0-34h20v-4H8v-12l3-1L0-88l-11 9 3 1v12h-2zM-3 0v-11h6V0z"/><path fill="#ffdb82" d="M-5-76H5v9H-5z"/><path d="M-43 0v-15h26V0" fill="#ffedd7"/><path d="M-49-14l17-12 20 12z"/>',
    "sail": '<path d="M-31-7h59l-9 7h-41zM-2-60h2v54h-2z"/><path d="M-5-58q-4 29-24 47h24zm7 9v38h22z" fill="#fffdf0"/>',
    "canoe": '<path d="M-45-12Q0-2 45-12L32 0h-64zM-9-8v-11h8v11"/><circle cx="-6" cy="-21" r="4"/><path d="M-11-17L9 3" stroke="currentColor" stroke-width="3"/>',
    "skiff": '<path d="M-41-12H37L24 0h-52zM-14-12v-15h26l9 15" /><path d="M-9-24H9l5 9H-9z" fill="#fffbec"/>',
    "crabber": '<use href="#skiff"/><path d="M-12-22v-23l27 24" stroke="currentColor" stroke-width="2" fill="none"/>',
    "whale": '<path d="M-8 0q-4-24-38-28 18-8 34 0L0-21q26-17 46-6Q15-21 8 0z"/>',
    "steamer": '<path d="M-56-13H54L43 0h-88zM9-19v-35h7v35m5 0v-35h7v35"/><path d="M-32-13v-15h69v15" fill="#fff5db"/><path d="M-38-27h80v-4h-80z"/><path d="M-28-20h59" stroke="currentColor" stroke-dasharray="6 4" stroke-width="6"/><circle cx="-39" cy="-12" r="11" fill="#ecad69"/>',
    "heron": '<path d="M-1 0v-22q-6-24 9-27t-2-20M4 0v-20" fill="none" stroke="currentColor" stroke-width="3"/><path d="M-1-40Q23-51 34-21L3-25zM10-68l-27 3 27 2z"/>',
    "silo": '<path d="M-42 0v-34l21-13L1-34V0" fill="#c87859"/><path d="M-49-32l16-16h24L7-32-22-42zM-31 0v-23h17V0M9 0v-54a12 12 0 0124 0V0z"/><path d="M10-53h22V0H10z" fill="#ffedc9"/>',
    "bridge": '<path d="M-82-6v-25L-67-46H57l22 15V-6H58v9H44v-9h-96v9h-14v-9z"/><path d="M-86-31l17-17H60l24 17z" fill="#ffeed4"/><path d="M-60-20H40" stroke="#cce1cb" stroke-width="10" stroke-dasharray="12 8"/>',
    "mill": '<path d="M-12 0L0-74 12 0M-8-13l13-20H-5l13 20" stroke="currentColor" fill="none" stroke-width="3"/><g transform="translate(0 -75)">'
    + "".join(
        f'<path d="M0 0l-5-30h9z" transform="rotate({n * 30})"/>' for n in range(12)
    )
    + "</g>",
    "bison": '<path d="M-24-2l-3-18-7 11-13-11 5-17 9-2q8-17 24-9 11 9 32 10 14 2 8 23l-6 15h-5l-3-15-28-1-5 16z"/><path d="M-40-31q-8-2-7-10l8 7" fill="#ffedbe"/>',
    "balloon": '<path d="M-4-12Q-55-65 0-77q55 12 4 65z" fill="#d67051"/><path d="M-2-12Q-25-65 0-77q25 12 2 65z" fill="#ffe6a9"/><path d="M-5-9H5L3 0h-6z"/>',
}


def landscape(code):
    land, tree, feature, tone = SCENES[code].split()
    r = Random(code)
    dry = land in ("mesa", "basin", "badlands")
    water = land in (
        "coast",
        "island",
        "keys",
        "lake",
        "bay",
        "dunes",
        "river",
        "glacier",
        "sound",
        "delta",
        "bluff",
    ) or feature in ("river", "bridge")
    ink = "#124e49"
    sun = {
        "gold": "#ffcd76",
        "coral": "#ffa485",
        "ice": "#ffda94",
        "rose": "#f6b099",
        "peach": "#ffbc7d",
    }[tone]
    shapes = dict(SHAPES)
    shapes.update(
        maple=shapes["oak"],
        peach=shapes["oak"],
        blossom=shapes["oak"],
        juniper=shapes["oak"],
        egret=shapes["heron"],
    )
    shapes.update(
        pier='<path d="M-126-20H95v6h-221zM-61-20v-21h35v21m-44-21 27-15 27 15z"/><path d="M-120-9H82" stroke="currentColor" stroke-width="18" stroke-dasharray="4 20"/>',
        stacks='<path d="M-75 0l14-9 13-43 11-12 4-18 16-4 21 14L19-9 42 0zM43 0l14-26 9 6 7 20z"/>',
        arch='<path d="M-112 0l26-32 13-55 26-11 83 6 14 22 11 49L87 0H28Q17-89-47-53L-65 0Z" fill="#a35841"/>',
        butte='<path d="M-97 0l51-35 5-37 12-2 2-27 29 2 3 58 11 3 7 13L81 0z" fill="#ac6549"/><path d="M-27-101l6 56-21 12-26 20 23-25 5-33 12-3" fill="#d98958"/>',
        surf='<path d="M-130 0q68-6 105-26t67 0Q10-38-2-16T75 0" fill="#f4fff6"/>',
        pasture='<path stroke="currentColor" stroke-width="5" d="M-120-19H93M-120-9H93M-100 0v-25m33 25v-25m33 25v-25M0 0v-25m33 25v-25m33 25v-25"/>',
        overlook='<path d="M-115 0l92-20 24-31 94-7 23 58z"/><use href="#spruce" transform="translate(27 -50) scale(.7)"/>',
    )
    parts = []
    emit = parts.append
    used = set()

    def draw(name, x, y, scale=1, color=ink):
        used.add(name)
        emit(
            f'<use href="#{name}" transform="translate({x} {y}) scale({scale:.2f})" fill="{color}" color="{color}"/>'
        )

    def path(fill, d):
        emit(f'<path fill="{fill}" d="{d}"/>')

    sunset = (
        r.randint(340, 395)
        if land in ("alpine", "glacier", "island")
        else r.randint(378, 550)
    )
    emit(f'<circle cx="{sunset}" cy="91" r="64" fill="{sun}"/>')
    path(
        "#ffffffcc",
        "M130 77q27-9 45-8 25-28 58-1 34 0 46 9zM529 51q42-26 60-9 26-1 40 9z",
    )
    emit(
        '<path fill="none" stroke="#38756e" stroke-width="2.5" stroke-linecap="round" d="M278 52q11-1 14 6 5-9 13-8m11-18q9 0 12 5 5-7 11-7m-15 43q8-1 11 4 5-6 10-6"/>'
    )
    for layer, color in enumerate(
        ("#bad9d0", "#8dbdb4", "#5c9c95")
        if not dry
        else ("#f2ceab", "#e2a478", "#bf7960")
    ):
        y = 120 + layer * 25
        d = f"M0 {y + 30}"
        for x in range(0, 801, 80):
            h = y + r.randint(-21, 21)
            if dry:
                d += f"L{x} {h + 18}l{r.randrange(6, 23)}-{r.randrange(12, 48)}h{r.randrange(20, 48)}l8 26"
            elif land in ("alpine", "glacier", "coast", "island", "bluff"):
                d += f"L{x} {h - r.randint(0, 32)}"
            elif land in ("prairie", "fields", "keys", "delta", "dunes"):
                d += f"Q{x + 35} {y + (h - y) // 2} {x + 80} {y + 9}"
            else:
                d += f"Q{x + 35} {h - 22} {x + 80} {h}"
        path(color, d + "V244H0Z")
        if layer == 0 and land in ("alpine", "glacier", "island", "basin"):
            x = r.randint(460, 535)
            emit(f'<g transform="translate({x} 0)">')
            path("#77ada5", "M-230 176l122-79 26-5 64-64 23-6 87 69 21-4 106 89z")
            path("#50928d", "M-5 26L-29 98-8 82l-61 86h259L72 99z")
            if land != "island":
                path(
                    "#fffef4",
                    "M-104 97l27-9 59-60 23-6 84 68-48-20 10 12-42-30-33 36 14-33-53 43 18-29z",
                )
            emit("</g>")
    if water:
        path("#abd5c9", "M0 172H800V245H0Z")
        emit(f'<g transform="translate({sunset} 172)" opacity=".6">')
        path(
            "#fff1c1",
            "M-42 0h91l-26 5h-43zM-25 9h40l12 4h-61zM-11 19h46l-9 3h-50zM-32 31h44l-7 4h-32zM-7 44h25l8 3h-40zM-11 61h26v3h-26z",
        )
        emit("</g>")
        if land == "dunes":
            path("#f2d699", "M0 182Q118 103 222 160L305 174 159 175 231 182Z")
        if land == "delta":
            path("#4b8977", "M0 176L128 150 241 173 301 179Z")
            for x in (102, 130, 175, 211):
                draw("cypress", x, 167, 0.48, "#4b8977")
        if code in ("MN", "MI", "ME", "ID"):
            path("#377b70", "M110 184Q239 145 332 184Z")
            for x in range(172, 292, 13):
                draw("spruce", x, 178, 0.2 + x % 9 / 24, "#377b70")
        for _ in range(22):
            width = r.randrange(14, 92)
            path(
                "#f2fbec",
                f"M{r.randrange(100, 780)} {r.randrange(175, 240)}h{width}v2h-{width}z",
            )
    else:
        path(
            "#edc779" if land in ("fields", "prairie", "mesa") else "#9ac3a1",
            "M0 189Q340 154 800 181V245H0Z",
        )
        path("#619983", "M0 192Q293 163 730 245H0Z")
        path("#317b70", "M0 226Q421 169 800 205V245H0Z")
        if land in ("fields", "prairie"):
            for x in range(50, 700, 95):
                path(
                    "#75a888",
                    f"M{x} 245Q{(x + 390) // 2} 208 390 199Q{(x + 455) // 2} 211 {x + 46} 245Z",
                )
        if code in ("MT", "CO", "WY", "TN", "VA"):
            path("#b2ded1", "M268 245Q517 214 349 204T401 185Q297 193 377 200T409 245Z")
        if dry:
            path("#ba7251", "M0 215Q110 156 290 213L377 222 181 219 256 225 0 245Z")
            path("#ffcf93", "M97 197Q135 185 271 210L176 203Z")
    if feature in ("city", "rowhouses"):
        x = 245
        while x < 577:
            h = r.randint(19, 97) if feature == "city" else r.randint(19, 36)
            w = r.randrange(14, 29)
            hue = r.choice(("#276863", "#447f79", "#245f5b"))
            path(hue, f"M{x} 172v-{h}h{w}v{h}z")
            path(
                "#ffdd97" if feature == "rowhouses" else "#7bb6ae",
                f"M{x + 5} {177 - h}h3v{h // 2}h-3z",
            )
            if feature == "rowhouses":
                path(hue, f"M{x} {173 - h}l{w // 2}-9 {w // 2} 9z")
            x += w - 1
    elif feature in ("river", "pines", "orchard"):
        for x in range(250, 635, 17):
            draw(
                "oak" if feature == "orchard" else "spruce",
                x,
                172 if water else 182,
                r.uniform(0.24, 0.47),
                r.choice(("#28675d", "#498877")),
            )
    elif feature in (
        "beacon",
        "silo",
        "bridge",
        "butte",
        "arch",
        "stacks",
        "overlook",
        "mill",
        "pier",
    ):
        path("#306c5e", "M345 173l53-17 87-6 93 23z")
        draw(
            feature,
            454,
            158 if feature not in ("pier", "stacks", "bridge") else 175,
            1.08,
        )
    elif feature == "balloon":
        draw(feature, 449, 116, 1.22)
        draw(feature, 336, 133, 0.62)
    elif feature == "bison":
        draw(feature, 448, 193, 0.96)
        draw(feature, 532, 199, 0.61)
    elif feature == "pasture":
        draw(feature, 466, 201, 0.91)
    else:
        draw(feature, 433, 205, 1.06, "#fffcde" if feature == "egret" else ink)
    if water and feature in ("city", "beacon", "rowhouses", "silo", "pier"):
        draw("sail", 322, 201, 0.61)
    if code in ("CT", "RI", "MD", "MA"):
        draw("sail", 234, 188, 0.47)
        draw("sail", 534, 206, 0.67)
    if code in ("MS", "LA", "AL", "FL", "AR"):
        for x in (255, 272, 318, 340, 552):
            emit(
                f'<ellipse cx="{x}" cy="{210 + x % 27}" rx="11" ry="3" fill="#56967a"/>'
            )
    if code == "VT":
        draw("maple", 270, 174, 0.8, "#d57045")
        draw("maple", 315, 174, 0.56, sun)
    if code == "KY":
        path(
            ink,
            "M290 201l6-25-8-17-13 5-3-4 13-13 5 2 13 13 30 1q12 0 16 24l-9-10 2 24h-5l-8-23-21 1-6 22h-4l2-20-6 20z",
        )
    path(ink, "M483 245Q597 212 645 211L737 178 800 178V245Z")
    spacing = {
        "grass": 12,
        "corn": 14,
        "reeds": 13,
        "spruce": 16,
        "redwood": 20,
        "palms": 65,
        "saguaro": 67,
        "sunflower": 49,
    }.get(tree, 36)
    for start in range(573, 822, spacing):
        x = start + r.randrange(-5, 6)
        y = 234 - int((x - 572) * 0.22)
        scale = r.uniform(0.41, 1.24) if spacing < 35 else r.uniform(0.7, 1.37)
        draw(tree, x, y, scale, ink)
    if tree in ("blossom", "aspen", "peach", "maple"):
        for x, c, h in [(640, sun, 0.80), (693, "#e29865", 1.08), (745, ink, 1.31)]:
            draw(tree, x, 221, h, c)
        path(ink, "M545 245Q649 189 800 203V245Z")
    if "crabber" in used:
        used.add("skiff")
    if "reeds" in used:
        used.add("grass")
    if "sunflower" in used:
        used.add("corn")
    if "overlook" in used:
        used.add("spruce")
    defs = "".join(f'<g id="{key}">{shapes[key]}</g>' for key in sorted(used))
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 245"><defs>'
        '<linearGradient id="fade"><stop stop-color="#fff" stop-opacity="0"/><stop offset=".32" stop-color="#fff"/></linearGradient>'
        '<mask id="edge"><path fill="url(#fade)" d="M0 0h800v245H0z"/></mask>'
        + defs
        + '</defs><g mask="url(#edge)">'
        + "".join(parts)
        + "</g></svg>\n"
    )


if __name__ == "__main__":
    directory = Path(__file__).resolve().parents[1] / "site" / "us" / "landscapes"
    directory.mkdir(exist_ok=True)
    for state in SCENES:
        (directory / (state + ".svg")).write_text(landscape(state))
