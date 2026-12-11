"""Speak chemical formulae, reactions and physical units before generic TeX expansion."""

import re

from .balanced import read_group

_ELEMENTS = {
    "H": ("hydrogen", "氢"),
    "C": ("carbon", "碳"),
    "N": ("nitrogen", "氮"),
    "O": ("oxygen", "氧"),
    "Na": ("sodium", "钠"),
    "Cl": ("chlorine", "氯"),
    "Fe": ("iron", "铁"),
    "Ca": ("calcium", "钙"),
    "K": ("potassium", "钾"),
    "S": ("sulfur", "硫"),
    "P": ("phosphorus", "磷"),
    "Mg": ("magnesium", "镁"),
    "Al": ("aluminium", "铝"),
    "Cu": ("copper", "铜"),
}
_COMPOUNDS = {
    "H2O": ("water", "水"),
    "CO2": ("carbon dioxide", "二氧化碳"),
    "NaCl": ("sodium chloride", "氯化钠"),
    "H2": ("hydrogen", "氢气"),
    "O2": ("oxygen", "氧气"),
    "N2": ("nitrogen", "氮气"),
}
_UNITS = {
    "m": ("metres", "米"),
    "cm": ("centimetres", "厘米"),
    "mm": ("millimetres", "毫米"),
    "km": ("kilometres", "千米"),
    "s": ("seconds", "秒"),
    "ms": ("milliseconds", "毫秒"),
    "kg": ("kilograms", "千克"),
    "g": ("grams", "克"),
    "mg": ("milligrams", "毫克"),
    "mol": ("moles", "摩尔"),
    "L": ("litres", "升"),
    "mL": ("millilitres", "毫升"),
    "K": ("kelvin", "开尔文"),
    "Hz": ("hertz", "赫兹"),
    "Pa": ("pascals", "帕斯卡"),
    "J": ("joules", "焦耳"),
    "W": ("watts", "瓦"),
    "N": ("newtons", "牛顿"),
    "V": ("volts", "伏"),
    "A": ("amperes", "安培"),
}


def _compound(value, index):
    if value in _COMPOUNDS:
        return _COMPOUNDS[value][index]

    def atom(m):
        count = m[2]
        element = _ELEMENTS.get(m[1], (m[1], m[1]))[index]
        return (count + " " + element if count else element) + " "

    return re.sub(r"([A-Z][a-z]?)(\d*)", atom, value).strip()


def _speak(body, command, language):
    index = int(language == "zh")
    if command == "pu":

        def unit(m):
            symbol, power = m.groups()
            value = _UNITS.get(symbol, (symbol, symbol))[index]
            if power:
                exponent = power.strip("^{}")
                if exponent in {"2", "3"}:
                    if index:
                        value = ("平方" if exponent == "2" else "立方") + value
                    else:
                        value += " squared" if exponent == "2" else " cubed"
                else:
                    value += " " + (
                        "的 " + exponent + " 次方" if index else "to the power " + exponent
                    )
            return value

        return re.sub(r"([A-Za-z]+)(\^?\{?-?\d+\}?)?", unit, body).replace(
            "/", (" per ", " 每 ")[index]
        )
    words = []
    for part in re.split(r"(<=>|<->|->|<-|(?<=\s)\+(?=\s))", body):
        if part in {"<=>", "<->", "->", "<-", "+"}:
            words.append(
                {
                    "<=>": ("in equilibrium with", "可逆生成"),
                    "<->": ("in equilibrium with", "可逆生成"),
                    "->": ("yields", "生成"),
                    "<-": ("is formed from", "来自"),
                    "+": ("plus", "加"),
                }[part][index]
            )
            continue
        # State and stoichiometric coefficient precede their molecule's spoken name.
        m = re.fullmatch(r"\s*(\d*)\s*([A-Z][A-Za-z0-9]*)(?:\((aq|s|l|g)\))?\s*", part)
        if m:
            words.extend((m[1], _compound(m[2], index)))
            if m[3]:
                words.append(
                    {
                        "aq": ("aqueous", "水溶液"),
                        "s": ("solid", "固态"),
                        "l": ("liquid", "液态"),
                        "g": ("gas", "气态"),
                    }[m[3]][index]
                )
        else:
            words.append(_compound(part, index))
    return " ".join(w for w in words if w)


def speech_chemistry(tex, language):
    result = []
    start = 0
    for match in re.finditer(r"\\(ce|pu)(?=\{)", tex):
        if match.start() < start:
            continue
        group = read_group(tex, match.end())
        if not group:
            continue
        body, end = group
        spoken = _speak(body, match[1], language)
        # Generated \text holds spoken words, not executable commands.
        words = re.sub(r"[{}\\]", " ", spoken)
        result.extend((tex[start : match.start()], r"\text{" + words + "}"))
        start = end
    return "".join(result) + tex[start:]
