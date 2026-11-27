"""Train the TTFS SNN on TRAIN flights, early-stop on VALIDATION flights.

Then fine-tune with 8-bit fake quantisation (quantisation-aware training).
Saves results/snn_float.pt and results/snn_qat.pt, plus a training figure.

Usage:  python train_snn.py [--seeds 3] [--epochs 60] [--asym 300]
  The network is trained on z* = -log10(1 - rho*) (see snn_model.py).
  --asym > 1 penalises predicting rho too HIGH (which starves the data
  photodiode and causes a rate outage) more than predicting it too low.
  Pick it on the VALIDATION utility printed at the end (see sweep_asym.py).
"""
import argparse
import copy
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch

from common import FEATURES, RESULTS, evaluate, load_dataset, splits, ttfs_spikes

from snn_model import TTFSSNN, z_target

LAMBDA = 5.0   # same utility weight as benchmark.py


def loss_fn(pred, target, asym):
    err = pred - target
    w = torch.where(err > 0, asym, 1.0)
    return (w * err ** 2).mean()


def run_epoch(model, X, y, opt, batch, asym, train=True):
    idx = torch.randperm(len(y)) if train else torch.arange(len(y))
    total, n = 0.0, 0
    model.train(train)
    for i in range(0, len(y), batch):
        b = idx[i:i + batch]
        spikes = ttfs_spikes(X[b])
        with torch.set_grad_enabled(train):
            pred = model(spikes, raw=True)          # z = -log10(1 - rho)
            loss = loss_fn(pred, y[b], asym)
            if train:
                opt.zero_grad()
                loss.backward()
                opt.step()
        total += loss.item() * len(b)
        n += len(b)
    return total / n


def val_utility(model, va):
    """Energy ratio and avoidable outage on validation flights (used to pick --asym)."""
    X = va[FEATURES].to_numpy(int)
    with torch.no_grad():
        rho = np.concatenate([model(ttfs_spikes(X[i:i + 8192])).numpy() for i in range(0, len(X), 8192)])
    p, ok = evaluate(rho, va.Pr_opt.to_numpy())
    feas = va.feasible.to_numpy() > 0.5
    e = p.sum() / va.P_star.sum()
    out = np.mean(~ok & feas)
    return e, out, e - LAMBDA * out


def train_one(seed, Xtr, ytr, Xva, yva, args):
    torch.manual_seed(seed)
    np.random.seed(seed)
    model = TTFSSNN(n_in=Xtr.shape[1], h1=args.h1, h2=args.h2)
    opt = torch.optim.Adam(model.parameters(), lr=args.lr)
    best, best_state, wait, hist = 1e9, None, 0, {"train": [], "val": []}
    for ep in range(args.epochs):
        tr = run_epoch(model, Xtr, ytr, opt, args.batch, args.asym, True)
        va = run_epoch(model, Xva, yva, None, 8192, args.asym, False)
        hist["train"].append(tr)
        hist["val"].append(va)
        print(f"  seed {seed} epoch {ep + 1:3d}  train {tr:.5f}  val {va:.5f}")
        if va < best - 1e-6:
            best, best_state, wait = va, copy.deepcopy(model.state_dict()), 0
        else:
            wait += 1
            if wait >= args.patience:
                break
    model.load_state_dict(best_state)
    return model, best, hist


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--h1", type=int, default=32, help="hidden layer 1 size")
    ap.add_argument("--h2", type=int, default=16, help="hidden layer 2 size")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--patience", type=int, default=6)
    ap.add_argument("--batch", type=int, default=2048)
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--asym", type=float, default=300.0)
    ap.add_argument("--qat_epochs", type=int, default=6)
    ap.add_argument("--max_train", type=int, default=60000,
                    help="random subsample of train rows (0 = all); 20 ms samples are highly correlated")
    ap.add_argument("--max_val", type=int, default=20000)
    args = ap.parse_args()

    df = load_dataset()
    tr, va, te = splits(df)
    if args.max_train:
        tr = tr.sample(n=min(args.max_train, len(tr)), random_state=0)
    if args.max_val:
        va = va.sample(n=min(args.max_val, len(va)), random_state=0)
    Xtr, ytr = tr[FEATURES].to_numpy(int), z_target(torch.tensor(tr.rho_star.to_numpy(), dtype=torch.float32))
    Xva, yva = va[FEATURES].to_numpy(int), z_target(torch.tensor(va.rho_star.to_numpy(), dtype=torch.float32))
    print(f"train {len(ytr)} samples ({tr.flight.nunique()} flights), val {len(yva)} ({va.flight.nunique()} flights)")

    t0 = time.time()
    runs = [train_one(s, Xtr, ytr, Xva, yva, args) for s in range(args.seeds)]
    vals = [r[1] for r in runs]
    print(f"validation loss per seed: {np.round(vals, 5)}  (mean {np.mean(vals):.5f} +- {np.std(vals):.5f})")
    model, best, hist = runs[int(np.argmin(vals))]
    torch.save(model.state_dict(), RESULTS / "snn_float.pt")
    e, o, u = val_utility(model, va)
    print(f"VALIDATION (asym {args.asym}): energy {100 * e:.2f} % of oracle, avoidable outage {100 * o:.2f} %, utility {u:.4f}")

    # Quantisation-aware fine-tuning at 8 bits
    qmodel = copy.deepcopy(model)
    qmodel.qat_bits = 8
    opt = torch.optim.Adam(qmodel.parameters(), lr=args.lr / 5)
    qbest, qstate = run_epoch(qmodel, Xva, yva, None, 8192, args.asym, False), copy.deepcopy(qmodel.state_dict())
    for ep in range(args.qat_epochs):
        run_epoch(qmodel, Xtr, ytr, opt, args.batch, args.asym, True)
        v = run_epoch(qmodel, Xva, yva, None, 8192, args.asym, False)
        print(f"  QAT epoch {ep + 1}  val {v:.5f}")
        if v < qbest:
            qbest, qstate = v, copy.deepcopy(qmodel.state_dict())
    qmodel.load_state_dict(qstate)
    torch.save(qmodel.state_dict(), RESULTS / "snn_qat.pt")
    print(f"float val loss {best:.5f} | 8-bit QAT val loss {qbest:.5f} | {time.time() - t0:.0f} s")
    e, o, u = val_utility(qmodel, va)
    print(f"VALIDATION QAT: energy {100 * e:.2f} % of oracle, avoidable outage {100 * o:.2f} %, utility {u:.4f}")

    # Figure: loss curves + one TEST flight (never seen in training)
    f_id = te.flight.unique()[0]
    tf = te[te.flight == f_id]
    with torch.no_grad():
        pred = model(ttfs_spikes(tf[FEATURES].to_numpy(int))).numpy()
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4))
    a1.plot(hist["train"], label="train")
    a1.plot(hist["val"], label="validation")
    a1.set_xlabel("Epoch"); a1.set_ylabel("Asymmetric MSE on z"); a1.set_yscale("log"); a1.grid(alpha=.4); a1.legend()
    a1.set_title("SNN training (best seed)")
    a2.plot(tf.t, tf.rho_star, "k--", label=r"$\rho^*$ (optimum)")
    a2.plot(tf.t, pred, "r", label="SNN (float)")
    a2.set_xlabel("Time (s)"); a2.set_ylabel(r"$\rho$"); a2.set_ylim(-0.02, 1.05); a2.grid(alpha=.4); a2.legend()
    a2.set_title(f"Held-out test snapshot {f_id}")
    fig.tight_layout()
    fig.savefig(RESULTS / "fig5_snn_training.pdf")
    print("saved results/fig5_snn_training.pdf")


if __name__ == "__main__":
    main()
