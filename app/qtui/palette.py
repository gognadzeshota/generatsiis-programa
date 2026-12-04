# -*- coding: utf-8 -*-
"""ფერები — დღე/ღამე, ერთ ადგილას. ღამის ფერები v59-ის theme.py-დან (GitHub dark / Primer).

Tk-ში კოდი დღის ფერებს წერდა და theme.py მათ „თარგმნიდა“. Qt-ში ფერი როლით აიღება (`C.card`, `C.text` …) —
გადართვისას მხოლოდ ლექსიკონი იცვლება და ფანჯარა ერთ კადრში თავიდან იხატება.
"""

LIGHT = {
    "bg": "#EEF2F7",        # გვერდის ფონი
    "card": "#FFFFFF",      # ბარათი/ფილა
    "card_hover": "#F7F9FC",
    "soft": "#F3F5F9",
    "border": "#D5DCE6",
    "navy": "#1F3A5F",      # ზედა ზოლი
    "nav_band": "#2A4870",
    "head_text": "#FFFFFF",
    "text": "#1E2A38",
    "muted": "#6B7785",
    "title": "#1F3A5F",     # NAVY სათაურად
    "blue": "#2E6BD9",
    "blue_d": "#2457B5",
    "green": "#2E9E5B",
    "green_d": "#24804A",
    "send": "#7A4FD0",
}

DARK = dict(LIGHT, **{
    "bg": "#0D1117",
    "card": "#161B22",
    "card_hover": "#1A2029",
    "soft": "#1C222B",
    "border": "#30363D",
    "navy": "#171C25",
    "nav_band": "#1C2330",
    "head_text": "#E6EDF3",
    "text": "#E6EDF3",
    "muted": "#8B949E",
    "title": "#CDD9E5",
})


class _Colors:
    """მიმდინარე პალიტრა: `C.card` → „#FFFFFF“ ან „#161B22“."""

    def __init__(self):
        self.mode = "light"
        self._p = LIGHT

    def set_mode(self, mode):
        self.mode = "dark" if mode == "dark" else "light"
        self._p = DARK if self.mode == "dark" else LIGHT

    def is_dark(self):
        return self.mode == "dark"

    def __getattr__(self, name):
        try:
            return self.__dict__["_p"][name]
        except KeyError:
            raise AttributeError(name)


C = _Colors()
