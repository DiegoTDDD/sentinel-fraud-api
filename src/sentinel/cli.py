"""Command line: generate data, train the model, create tenants."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sentinel.config import get_settings
from sentinel.db import make_engine, make_session_factory
from sentinel.migrate import run_migrations


def _generate(args: argparse.Namespace) -> None:
    from sentinel.synthetic import generate_transactions

    df = generate_transactions(n_customers=args.n_customers, days=args.days, seed=args.seed)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"Wrote {len(df):,} transactions ({df['is_fraud'].mean():.2%} fraud) to {out}")


def _train(args: argparse.Namespace) -> None:
    from sentinel.ml import save_bundle, train_from_synthetic

    bundle = train_from_synthetic(n_customers=args.n_customers, days=args.days, seed=args.seed)
    path = args.out or get_settings().model_path
    save_bundle(bundle, path)
    print(f"Saved {bundle.version} to {path}")
    print(json.dumps(bundle.metrics, indent=2))


def _create_tenant(args: argparse.Namespace) -> None:
    from sentinel.services import create_tenant

    engine = make_engine(get_settings().database_url)
    run_migrations(engine)
    with make_session_factory(engine)() as session:
        tenant, key = create_tenant(session, args.name, args.threshold)
    print(f"Tenant {tenant.id} ({tenant.name}) created.")
    print(f"API key (shown only once): {key}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="sentinel", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="Generate a synthetic transaction CSV")
    g.add_argument("--n-customers", type=int, default=2000)
    g.add_argument("--days", type=int, default=45)
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--out", default="data/transactions.csv")
    g.set_defaults(func=_generate)

    t = sub.add_parser("train", help="Train and save the fraud model")
    t.add_argument("--n-customers", type=int, default=2000)
    t.add_argument("--days", type=int, default=45)
    t.add_argument("--seed", type=int, default=42)
    t.add_argument("--out", default=None)
    t.set_defaults(func=_train)

    c = sub.add_parser("create-tenant", help="Create a tenant and print its API key")
    c.add_argument("name")
    c.add_argument("--threshold", type=float, default=None)
    c.set_defaults(func=_create_tenant)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
