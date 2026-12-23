"""Reconcile the v22 T8 specialization with DUL1, the v7 steering control and Adreno."""
import argparse
import os

from dtm_join import pinned
from dtm_raw import ROOT,render_capture,replay_capture,worker_capture
from gs_series import dual_population
from ordered_clock_audit import dual_dispatch
import toca_dual


PGS=ROOT/"dual-v22"
WORKER=ROOT/"dtm-dual-worker-v22"
MIXED=(0,1,318,2980751485,1361,90,2836,9745,4096,8192)


def proof(first=None):
    data=toca_dual.audit(first)
    if (any(data["stats"][k]!=v for k,v in dual_population(first or "toca2").items()) or
            data["skipped"]!=([] if first else [MIXED])):
        raise ValueError("unmatched DUL1 population or mixed checkpoint")
    base=ROOT/("toca-dual-pgs-v1-8700" if first else "dtm-dual-v1-26")
    digest=("897a9a3b2c6d67e1c281d1751863ab9cb6eef9bd14e5e804c264102e5cd5340a" if first else
            "01a27ca21e0cc0ed1501a7b7d8cb77e216450b3e5846084c8475fd1a2a1a448e")
    return base,pinned(base/"dual-order-v1.json",digest),data


def placement():
    base,ref,_=proof()
    binary=pinned(WORKER,"d62e4de4824ccb1d7010bc7ac4d2936f3425587db31b93876214f282cc2e231f")
    rows=toca_dual.rows(base/"raster.log.gz")
    if next(rows)[0]!=MIXED: raise ValueError("missing general checkpoint draw")
    expected=[(*h[:5],int(h[4]>=16)) for h,*_ in rows]
    return worker_capture(binary,base,ref,63,"dual",expected,1699,0)


def steering():
    binary=pinned(ROOT/"dtm-real-v22","1ec7052a81ef7b003f8d16a4063a3bb5673e294002d32440cbf9135d80724483")
    render_capture(binary,WORKER.with_suffix(".json"),63,placement())


def pgs():
    _,ref,data=proof(8700)
    binary=pinned(PGS/"replay","8007c9aa3a731baca795af99d3da20e25a641210d36ae0c570d639b087ef69ed")
    replay_capture(binary,ref,data,63,22,"dual","general",dual_population,dual_dispatch)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    checks=dict(pgs=pgs,placement=placement,steering=steering)
    cli.add_argument("check",choices=checks)
    os.umask(0o077)
    checks[cli.parse_args().check]()
