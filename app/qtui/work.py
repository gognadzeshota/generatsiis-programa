# -*- coding: utf-8 -*-
"""ფონური ნაკადი და ფაილების საერთო დამხმარეები — ეკრანები (ბრძანება, წერილი …) ამათ იყენებს."""
import datetime as _dt
import os
import queue
import threading
import time
import traceback
from itertools import count

import userdata as ud

VERSION = [""]          # გამშვები ავსებს (errors.log-ში რომ ჩანდეს)


def log_error(text, version=None):
    try:
        os.makedirs(ud.DATA_DIR, exist_ok=True)
        with open(os.path.join(ud.DATA_DIR, "errors.log"), "a", encoding="utf-8") as f:
            f.write(f"\n===== {_dt.datetime.now():%Y-%m-%d %H:%M:%S}  v{version or VERSION[0]} (Qt)\n{text}\n")
    except Exception:
        pass


class Worker:
    """ერთადერთი ფონური ნაკადი: დოკუმენტები მუშავდება რიგრიგობით, არასოდეს ერთდროულად.
    (ორი ერთდროული დამუშავება OCR-ს აზიანებდა და ფანჯარა „უხმოდ“ ითიშებოდა.)"""
    running = False
    idle_since = 0.0

    def __init__(self):
        self.q = queue.PriorityQueue()
        self._n = count()
        threading.Thread(target=self._loop, daemon=True).start()

    def submit(self, fn, priority=1):
        """priority 0 — სწრაფი სამუშაო (ფაილის ტიპის ამოცნობა) რიგში წინ გადის."""
        self.q.put((priority, next(self._n), fn))

    def idle_for(self):
        """რამდენი წამია, რაც ნაკადი არაფერს აკეთებს (0 — მუშაობს ან რიგში რამე დგას)."""
        if self.running or not self.q.empty():
            return 0.0
        return time.perf_counter() - self.idle_since

    def _loop(self):
        while True:
            _, _, fn = self.q.get()
            self.running = True
            try:
                fn()
            except Exception:
                log_error(traceback.format_exc())
            finally:
                self.running = False
                self.idle_since = time.perf_counter()


def expand_paths(paths, supported):
    """ჩაგდებული/არჩეული ელემენტები → მხარდაჭერილი ფაილები. საქაღალდის ჩაგდებისას მისი
    PDF/DjVu ფაილებიც ემატება (ქვესაქაღალდეების ჩათვლით)."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                for n in sorted(names):
                    if n.lower().endswith(supported) and not n.startswith("~$"):
                        out.append(os.path.join(root, n))
        elif p.lower().endswith(supported):
            out.append(p)
    return out


def path_key(p):
    """ერთი და იგივე ფაილი სხვადასხვა ჩაწერით (C:/… და c:\\…) — ორჯერ არ დაემატება."""
    return os.path.normcase(os.path.abspath(p))
