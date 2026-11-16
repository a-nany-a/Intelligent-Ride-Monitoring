"""Live / replay inference with a ring buffer (Phase 8).

The model needs +-6 s of context around a window centre (heading change over 12 s),
so the live classifier reports the moment `now - LAG` where LAG = 6.5 s.
"""
from __future__ import annotations

import collections
import time

import numpy as np
import pandas as pd

from .data import ride_from_arrays
from .events import heading_change
from .features import dino_change_features, dino_window_seq, flow_features, sensor_features


class RingBuffer:
    def __init__(self, seconds: float, rate: float, width: int):
        self.n = int(seconds * rate * 1.3)
        self.buf = np.zeros((self.n, width))
        self.i = 0
        self.full = False

    def push(self, row):
        self.buf[self.i] = row
        self.i = (self.i + 1) % self.n
        self.full |= self.i == 0

    def get(self):
        return np.concatenate([self.buf[self.i:], self.buf[:self.i]]) if self.full else self.buf[:self.i]


class StreamClassifier:
    def __init__(self, cfg, bundle, buffer_s=20.0, lag_s=6.5):
        self.cfg, self.bundle = cfg, bundle
        self.model, self.classes, self.T = bundle["model"], bundle["classes"], bundle["T"]
        self.rb = RingBuffer(buffer_s, cfg["signal"]["fs"], 8)   # t ax ay az gx gy gz speed
        self.lag = lag_s
        self.orientation = None
        self.vibration = None
        self.calib = []
        self.recent = collections.deque(maxlen=cfg["postprocess"]["smooth_windows"])
        self.cur = None
        self.events = []
        self.flow = None
        self.dino = None
        self.latency_ms = []

    def set_video(self, flow: pd.DataFrame | None, dino):
        self.flow, self.dino = flow, dino

    def push_imu(self, t, acc, gyr, speed):
        self.rb.push([t, *acc, *gyr, speed])
        if self.orientation is None:
            self.calib.append([t, *acc, *gyr, speed])

    def _calibrate(self):
        from .data import estimate_orientation
        a = np.asarray(self.calib)
        r = ride_from_arrays(self.cfg, "live", a[:, 0], a[:, 1:4], a[:, 4:7], a[:, 7])
        self.orientation, self.vibration = r.info["orientation"], r.vibration
        self.calib = None

    def step(self, now):
        """Classify the window centred at now - lag. Returns finished events (list)."""
        if self.orientation is None:
            if self.calib and self.calib[-1][0] - self.calib[0][0] >= 30.0:
                self._calibrate()
            else:
                return []
        t0 = time.perf_counter()
        a = self.rb.get()
        a = a[a[:, 0] <= now]
        if len(a) < 10 or a[-1, 0] - a[0, 0] < 2 * self.lag:
            return []
        ride = ride_from_arrays(self.cfg, "live", a[:, 0], a[:, 1:4], a[:, 4:7], a[:, 7],
                                orientation=self.orientation, vibration=self.vibration)
        fs = self.cfg["signal"]["fs"]
        c = np.array([int(np.searchsorted(ride.t, now - self.lag))])
        if c[0] - self.T // 2 < 0 or c[0] + self.T // 2 > len(ride.t):
            return []
        feats = sensor_features(ride, c, self.T, self.cfg["window"]["context_s"], fs)
        fl = self.flow[self.flow.timestamp <= now] if self.flow is not None else None
        dn = None
        if self.dino is not None:
            m = self.dino[0] <= now
            dn = (self.dino[0][m], self.dino[1][m]) if m.sum() > 10 else None
        feats = pd.concat([feats, flow_features(ride, c, self.T, fl if fl is not None and len(fl) > 20 else None, fs),
                           dino_change_features(ride, c, dn)], axis=1)
        h = self.T // 2
        Xw = ride.X[c[0] - h: c[0] + h].T[None].astype(np.float32)
        seq, mask = dino_window_seq(ride, c, self.T, dn, fs)
        s = mask.sum(1, keepdims=True)
        dm = (seq * mask[..., None]).sum(1) / np.maximum(s, 1)
        dm[s[:, 0] == 0] = np.nan
        P = self.model.predict_proba(dict(X=Xw, feats=feats.to_numpy(np.float32), dino=seq, dino_mask=mask, dino_mean=dm))[0]
        self.latency_ms.append((time.perf_counter() - t0) * 1000)
        lab = self.classes[int(P.argmax())]
        self.recent.append(lab)
        if lab != "speed_breaker":
            vals = [x for x in self.recent if x != "speed_breaker"]
            lab = max(set(vals), key=vals.count) if vals else lab
        tc = now - self.lag
        pl = float(P[self.classes.index(lab)])   # probability of the label we report (may differ from argmax after smoothing)
        out = []
        if self.cur is None:
            self.cur = dict(label=lab, start_s=tc, end_s=tc, conf=[pl], ride=None)
        elif lab == self.cur["label"]:
            self.cur["end_s"] = tc; self.cur["conf"].append(pl)
        else:
            out.append(self._finish(ride))
            self.cur = dict(label=lab, start_s=tc, end_s=tc, conf=[pl])
        return [e for e in out if e]

    def _finish(self, ride):
        e = self.cur
        ec = self.cfg["postprocess"]
        lab = e["label"]
        dh = heading_change(ride, e["start_s"], e["end_s"]) if lab in ("left_turn", "right_turn", "u_turn") else 0.0
        if lab == "u_turn" and abs(dh) < ec["uturn_demote_deg"]:
            lab = "left_turn" if dh > 0 else "right_turn"
        stride = self.cfg["window"]["stride"] / self.cfg["signal"]["fs"]
        dur = e["end_s"] - e["start_s"] + stride
        if lab != "straight" and dur < ec["min_event_s"].get(lab, 0):
            return None
        ev = dict(label=lab, start_s=round(e["start_s"] - stride / 2, 2), end_s=round(e["end_s"] + stride / 2, 2),
                  confidence=round(float(np.mean(e["conf"])), 3), heading_change_deg=round(dh, 1))
        self.events.append(ev)
        return ev
