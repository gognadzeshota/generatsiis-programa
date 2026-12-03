# -*- coding: utf-8 -*-
"""დიაგნოსტიკა (ჩართვა: settings.json → "perf_log": true). მთავარი ნაკადის „გაჭედვისას“ (>120 მწმ პასუხის
გარეშე) ფონური ნაკადი იღებს მისი სტეკის ნიმუშებს და %APPDATA%\\Brdzaneba\\perf.log-ში წერს, რომელი ფუნქციები
იკავებს დროს. ჩვეულებრივ გამორთულია და პროგრამას არ ანელებს."""
import collections
import os
import sys
import threading
import time
import traceback

_beat = [time.perf_counter()]
_samples = collections.Counter()
_stalls = []
_lock = threading.Lock()


def start(root, path):
    main_id = threading.main_thread().ident

    def tick():
        _beat[0] = time.perf_counter()
        root.after(10, tick)
    tick()

    def watch():
        last_flush = time.perf_counter()
        stall_t0 = None
        while True:
            time.sleep(0.01)
            now = time.perf_counter()
            lag = now - _beat[0]
            if lag > 0.12:
                if stall_t0 is None:
                    stall_t0 = _beat[0]
                fr = sys._current_frames().get(main_id)
                if fr is not None:
                    st = traceback.extract_stack(fr)[-14:]
                    key = " <- ".join(f"{os.path.basename(f.filename)}:{f.name}:{f.lineno}" for f in reversed(st))
                    with _lock:
                        _samples[key] += 1
            elif stall_t0 is not None:
                with _lock:
                    _stalls.append((time.strftime("%H:%M:%S"), now - stall_t0))
                stall_t0 = None
            if now - last_flush > 5:
                last_flush = now
                flush(path)
    threading.Thread(target=watch, daemon=True).start()


def mark(text, path):
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%H:%M:%S')} {text}\n")
    except OSError:
        pass


def flush(path):
    with _lock:
        if not _samples and not _stalls:
            return
        top = _samples.most_common(25)
        stalls = list(_stalls)
        _samples.clear()
        _stalls.clear()
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"===== {time.strftime('%H:%M:%S')} stalls: " +
                     ", ".join(f"{t} {d * 1000:.0f}ms" for t, d in stalls) + "\n")
            for k, n in top:
                fh.write(f"{n * 10:6d}ms  {k}\n")
    except OSError:
        pass
