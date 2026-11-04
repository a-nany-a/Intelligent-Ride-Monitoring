"""Model definitions + a uniform fit/predict interface.

Feature sets
  sensor        : IMU+GPS hand-made features only
  sensor+flow   : + teammate's optical-flow video features   (cheap - runs on the Pi)
  sensor+video  : + optical flow + DINOv2 scene-change features + DINOv2 PCA
Model kinds
  lgbm          : LightGBM on the hand-made features
  tst           : paper2 Time-Series Transformer on raw windows (+ context scalars)
  tst_fusion    : TST + flow features + DINOv2 frame GRU, with video dropout
"""
from __future__ import annotations

import math

import numpy as np

from .features import CLASSES

SENSOR_CTX = None  # filled lazily: names of scalar context features fed to the TST


def class_weights(y: np.ndarray, n_classes: int, power: float = 0.5) -> np.ndarray:
    cnt = np.bincount(y, minlength=n_classes).astype(float)
    w = (cnt.sum() / np.maximum(cnt, 1)) ** power
    return w / w[cnt > 0].mean()


def select_columns(names: list[str], fset: str) -> list[int]:
    out = []
    for i, n in enumerate(names):
        is_flow = n.startswith("vid_")
        is_dino = n.startswith("dino_")
        if fset == "sensor" and (is_flow or is_dino):
            continue
        if fset == "sensor+flow" and is_dino:
            continue
        if fset == "flow" and not is_flow:
            continue
        if fset == "video" and not (is_flow or is_dino):
            continue
        out.append(i)
    return out


# --------------------------------------------------------------------------- LightGBM
class LGBMModel:
    kind = "lgbm"

    def __init__(self, cfg, fset, n_classes):
        self.cfg, self.fset, self.n_classes = cfg, fset, n_classes
        self.pca = None

    def _X(self, d, fit=False):
        X = d["feats"][:, self.cols]
        if self.fset in ("sensor+video", "video"):
            emb = d["dino_mean"]
            if fit:
                from sklearn.decomposition import PCA
                ok = ~np.isnan(emb).any(1)
                self.pca = PCA(self.cfg["video"]["dino_pca"], random_state=0).fit(emb[ok])
            z = np.full((len(emb), self.pca.n_components_), np.nan, np.float32)
            ok = ~np.isnan(emb).any(1)
            if ok.any():
                z[ok] = self.pca.transform(emb[ok])
            X = np.hstack([X, z])
        return X

    def fit(self, tr, va, feat_names):
        import lightgbm as lgb
        self.cols = select_columns(feat_names, self.fset)
        self.names = [feat_names[i] for i in self.cols]
        p = dict(self.cfg["lightgbm"])
        es = p.pop("early_stopping_rounds")
        w = class_weights(tr["y"], self.n_classes)
        Xtr = self._X(tr, fit=True)
        self.m = lgb.LGBMClassifier(objective="multiclass", num_class=self.n_classes, verbose=-1,
                                    random_state=0, n_jobs=8, **p)
        kw = {}
        if va is not None and len(va["y"]):
            kw = dict(eval_set=[(self._X(va), va["y"])], callbacks=[lgb.early_stopping(es, verbose=False)])
        self.m.fit(Xtr, tr["y"], sample_weight=w[tr["y"]], **kw)
        return self

    def predict_proba(self, d):
        P = self.m.predict_proba(self._X(d))
        out = np.zeros((len(P), self.n_classes))
        out[:, self.m.classes_] = P
        return out


# --------------------------------------------------------------------------- TST
def _torch():
    import torch
    import torch.nn as nn
    return torch, nn


def build_tst(n_ch, n_ctx, n_flow, n_classes, cfg, use_video):
    torch, nn = _torch()
    c = cfg["tst"]

    class PosEnc(nn.Module):
        def __init__(self, d, L=1024):
            super().__init__()
            pe = torch.zeros(L, d)
            pos = torch.arange(L).unsqueeze(1)
            div = torch.exp(torch.arange(0, d, 2) * (-math.log(10000.0) / d))
            pe[:, 0::2] = torch.sin(pos * div); pe[:, 1::2] = torch.cos(pos * div)
            self.register_buffer("pe", pe)

        def forward(self, x):
            return x + self.pe[: x.size(1)]

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            d = c["d_model"]
            self.emb = nn.Sequential(nn.Conv1d(n_ch, 64, 9, padding=4), nn.ReLU(),
                                     nn.Conv1d(64, d, 3, padding=1), nn.ReLU())
            self.pos = PosEnc(d)
            layer = nn.TransformerEncoderLayer(d, c["heads"], c["ff"], c["dropout"], batch_first=True, norm_first=True)
            self.enc = nn.TransformerEncoder(layer, c["layers"], enable_nested_tensor=False)
            self.ctx = nn.Sequential(nn.Linear(n_ctx, 32), nn.ReLU())
            h = d + 32
            self.use_video = use_video
            if use_video:
                self.flow = nn.Sequential(nn.Linear(n_flow, 32), nn.ReLU())
                self.vproj = nn.Linear(384, 32)
                self.gru = nn.GRU(32, 32, batch_first=True)
                h += 64
            self.drop = nn.Dropout(0.2)
            self.head = nn.Linear(h, n_classes)
            self._mask = None

        def attn_mask(self, L, device):
            if self._mask is None or self._mask.size(0) != L:
                i = torch.arange(L)
                self._mask = (i[None] - i[:, None]).abs() > c["attn_window"] // 2
            return self._mask.to(device)

        def forward(self, x, ctx, flow=None, dino=None, dmask=None):
            z = self.emb(x).transpose(1, 2)
            z = self.enc(self.pos(z), mask=self.attn_mask(z.size(1), z.device))
            parts = [z.mean(1), self.ctx(ctx)]
            if self.use_video:
                parts.append(self.flow(flow))
                v, _ = self.gru(self.vproj(dino) * dmask.unsqueeze(-1))
                parts.append(v[:, -1])
            return self.head(self.drop(torch.cat(parts, 1)))

    return Net()


CTX_PREFIX = ("heading_", "speed_ctx", "yawabs_ctx")


class TSTModel:
    kind = "tst"

    def __init__(self, cfg, fset, n_classes, seed=0):
        self.cfg, self.fset, self.n_classes, self.seed = cfg, fset, n_classes, seed
        self.use_video = fset != "sensor"
        self.history = []

    def _prep(self, d):
        torch, _ = _torch()
        X = (d["X"] - self.xm) / self.xs
        ctx = np.nan_to_num((d["feats"][:, self.ctx_cols] - self.cm) / self.cs)
        out = [torch.from_numpy(X.astype(np.float32)), torch.from_numpy(ctx.astype(np.float32))]
        if self.use_video:
            fl = d["feats"][:, self.flow_cols]
            fl = np.nan_to_num((fl - self.fm) / self.fsd)
            out += [torch.from_numpy(fl.astype(np.float32)),
                    torch.from_numpy(np.nan_to_num(d["dino"].astype(np.float32))),
                    torch.from_numpy(d["dino_mask"].astype(np.float32))]
        return out

    def fit(self, tr, va, feat_names):
        torch, nn = _torch()
        torch.manual_seed(self.seed); np.random.seed(self.seed)
        torch.set_num_threads(8)
        c = self.cfg["tst"]
        self.ctx_cols = [i for i, n in enumerate(feat_names) if n.startswith(CTX_PREFIX)]
        self.flow_cols = [i for i, n in enumerate(feat_names) if n.startswith(("vid_", "dino_change"))]
        self.xm = tr["X"].mean((0, 2), keepdims=True)[0]; self.xs = tr["X"].std((0, 2), keepdims=True)[0] + 1e-6
        C = tr["feats"][:, self.ctx_cols]; self.cm = np.nanmean(C, 0); self.cs = np.nanstd(C, 0) + 1e-6
        F = tr["feats"][:, self.flow_cols]; self.fm = np.nanmean(F, 0); self.fsd = np.nanstd(F, 0) + 1e-6
        self.net = build_tst(tr["X"].shape[1], len(self.ctx_cols), len(self.flow_cols), self.n_classes, self.cfg, self.use_video)
        opt = torch.optim.AdamW(self.net.parameters(), lr=c["lr"], weight_decay=c["weight_decay"])
        w = torch.tensor(class_weights(tr["y"], self.n_classes), dtype=torch.float32)
        loss_fn = nn.CrossEntropyLoss(weight=w, label_smoothing=c["label_smoothing"])
        T = self._prep(tr); y = torch.from_numpy(tr["y"]).long()
        V = self._prep(va) if va is not None else None
        best, best_state, bad = 1e9, None, 0
        n = len(y)
        for ep in range(c["epochs"]):
            self.net.train()
            perm = torch.randperm(n)
            tot = 0.0
            for b in range(0, n, c["batch"]):
                idx = perm[b:b + c["batch"]]
                xb = [t[idx] for t in T]
                xb[0] = self._augment(xb[0])
                if self.use_video:   # video dropout: model must also work without the camera
                    drop = (torch.rand(len(idx)) < c["video_dropout"]).float()
                    xb[2] = xb[2] * (1 - drop[:, None]); xb[4] = xb[4] * (1 - drop[:, None])
                opt.zero_grad()
                loss = loss_fn(self.net(*xb), y[idx])
                loss.backward()
                nn.utils.clip_grad_norm_(self.net.parameters(), 1.0)
                opt.step()
                tot += loss.item() * len(idx)
            rec = dict(epoch=ep, train_loss=tot / n)
            if V is not None:
                self.net.eval()
                with torch.no_grad():
                    lv = loss_fn(self.net(*V), torch.from_numpy(va["y"]).long()).item()
                    pv = self.net(*V).argmax(1).numpy()
                from sklearn.metrics import f1_score
                rec.update(val_loss=lv, val_f1=f1_score(va["y"], pv, average="macro"))
                if lv < best - 1e-4:
                    best, bad = lv, 0
                    best_state = {k: v.clone() for k, v in self.net.state_dict().items()}
                else:
                    bad += 1
                    if bad >= c["patience"]:
                        self.history.append(rec); break
            self.history.append(rec)
        if best_state is not None:
            self.net.load_state_dict(best_state)
        return self

    # pickling: the nn.Module class is built inside a function, so store weights + dims
    def __getstate__(self):
        s = self.__dict__.copy()
        net = s.pop("net", None)
        if net is not None:
            s["_state"] = {k: v.cpu() for k, v in net.state_dict().items()}
            s["_dims"] = (self.xm.shape[0], len(self.ctx_cols), len(self.flow_cols))
        return s

    def __setstate__(self, s):
        state = s.pop("_state", None); dims = s.pop("_dims", None)
        self.__dict__.update(s)
        if state is not None:
            self.net = build_tst(dims[0], dims[1], dims[2], self.n_classes, self.cfg, self.use_video)
            self.net.load_state_dict(state)
            self.net.eval()

    def _augment(self, x):
        torch, _ = _torch()
        x = x * (1 + 0.05 * torch.randn(x.size(0), x.size(1), 1)) + 0.03 * torch.randn_like(x)
        return x

    def predict_proba(self, d):
        torch, _ = _torch()
        self.net.eval()
        V = self._prep(d)
        out = []
        with torch.no_grad():
            for b in range(0, len(V[0]), 1024):
                out.append(torch.softmax(self.net(*[v[b:b + 1024] for v in V]), 1).numpy())
        return np.concatenate(out)


def make_model(kind, cfg, fset, n_classes):
    if kind == "lgbm":
        return LGBMModel(cfg, fset, n_classes)
    return TSTModel(cfg, fset, n_classes)
