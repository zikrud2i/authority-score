"""Build data/scores.db from a downloaded release.

    python -m pipeline.build_db                       # newest downloaded release
    python -m pipeline.build_db --release cc-main-2026-sep-oct-nov
    python -m pipeline.build_db --limit-edges 5000000 # quick trial run on part of the data

Steps (each is skipped if its output already exists; pass --force to redo):
  1. linking domains   stream the edges file and count incoming links per domain id
                       (edges are unique domain->domain pairs, so the count = unique linking domains)
  2. join              vertices (id -> name) + linking counts + ranks (harmonic centrality, PageRank)
  3. export            write the SQLite file the API reads, sorted by domain, then swap it in atomically

Memory: built for an 8 GB machine. Step 1 keeps one int32 per domain in RAM (~0.6 GB);
step 2 runs in DuckDB with a memory cap and spills to data/<release>/duckdb_tmp.
"""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np
import pyarrow.csv as pacsv
import pyarrow as pa

import scoredb
from common import load_config, resolve


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def find_release(data_dir: Path, release: str | None) -> Path:
    if release:
        path = data_dir / release
    else:
        candidates = sorted(p for p in data_dir.glob("cc-main-*") if (p / "graphinfo.json").exists())
        if not candidates:
            raise SystemExit(f"No downloaded release in {data_dir}. Run: python -m pipeline.download")
        path = candidates[-1]
    for part in ("vertices", "edges", "ranks"):
        f = path / f"{path.name}-domain-{part}.txt.gz"
        if not f.exists():
            raise SystemExit(f"Missing {f}. Run: python -m pipeline.download --release {path.name}")
    return path


def tsv_reader(path: Path, names: list[str], types: dict, skip_rows: int = 0, block_mb: int = 64):
    """Stream a gzipped tab-separated file as Arrow record batches (no quoting in Common Crawl files)."""
    return pacsv.open_csv(
        path,
        read_options=pacsv.ReadOptions(column_names=names, skip_rows=skip_rows, block_size=block_mb << 20),
        parse_options=pacsv.ParseOptions(delimiter="\t", quote_char=False, escape_char=False),
        convert_options=pacsv.ConvertOptions(column_types=types, include_columns=list(types)),
    )


def linking_file(rel: Path, limit_edges: int | None) -> Path:
    # Trial runs get their own file so a later full build never reuses partial counts.
    return rel / (f"linking_domains.limit-{limit_edges}.npy" if limit_edges else "linking_domains.npy")


def step_linking(rel: Path, total_nodes: int, limit_edges: int | None) -> Path:
    out = linking_file(rel, limit_edges)
    counts = np.zeros(total_nodes, dtype=np.int32)
    reader = tsv_reader(rel / f"{rel.name}-domain-edges.txt.gz", ["from_id", "to_id"], {"to_id": pa.uint32()})
    seen, next_log, started = 0, 100_000_000, time.time()
    for batch in reader:
        to_ids = batch.column(0).to_numpy(zero_copy_only=False)
        if limit_edges is not None:
            to_ids = to_ids[: max(0, limit_edges - seen)]
        # np.unique per batch keeps memory small; bincount(minlength=N) would allocate N int64s every batch.
        ids, n = np.unique(to_ids, return_counts=True)
        counts[ids] += n.astype(np.int32)
        seen += len(to_ids)
        if seen >= next_log:
            log(f"  {seen:,} links counted ({seen / max(1, time.time() - started):,.0f}/s)")
            next_log += 100_000_000
        if limit_edges is not None and seen >= limit_edges:
            break
    np.save(out, counts)
    log(f"  {seen:,} links, {int((counts > 0).sum()):,} domains have at least one linking domain")
    return out


def step_join(rel: Path, linking_path: Path, min_linking: int, con: duckdb.DuckDBPyConnection) -> None:
    counts = np.load(linking_path, mmap_mode="r")

    # Vertices + linking counts, filtered early so the join only sees domains we will keep.
    con.execute("CREATE OR REPLACE TABLE v (rev VARCHAR, linking_domains INTEGER, hosts INTEGER)")
    reader = tsv_reader(rel / f"{rel.name}-domain-vertices.txt.gz", ["id", "rev", "hosts"],
                        {"id": pa.uint32(), "rev": pa.string(), "hosts": pa.int32()})
    kept = 0
    for batch in reader:
        ids = batch.column(0).to_numpy(zero_copy_only=False)
        linking = np.asarray(counts[ids])
        mask = linking >= min_linking
        if not mask.any():
            continue
        chunk = pa.table({
            "rev": batch.column(1).filter(pa.array(mask)),
            "linking_domains": pa.array(linking[mask], type=pa.int32()),
            "hosts": batch.column(2).filter(pa.array(mask)),
        })
        con.register("chunk", chunk)
        con.execute("INSERT INTO v SELECT * FROM chunk")
        con.unregister("chunk")
        kept += int(mask.sum())
    log(f"  {kept:,} domains with >= {min_linking} linking domains")

    ranks = (rel / f"{rel.name}-domain-ranks.txt.gz").as_posix()
    con.execute(f"""
        CREATE OR REPLACE TABLE joined AS
        SELECT array_to_string(list_reverse(string_split(v.rev, '.')), '.') AS domain,
               r.hc_pos, r.pr_pos, v.linking_domains, v.hosts
        FROM v
        JOIN read_csv('{ranks}', delim='\t', header=false, skip=1, quote='', escape='',
                      columns={{'hc_pos': 'INTEGER', 'hc_val': 'DOUBLE', 'pr_pos': 'INTEGER',
                                'pr_val': 'DOUBLE', 'rev': 'VARCHAR', 'n_hosts': 'INTEGER'}}) r
          ON r.rev = v.rev
    """)
    con.execute("DROP TABLE v")
    log(f"  joined {con.execute('SELECT count(*) FROM joined').fetchone()[0]:,} rows")


def step_export(rel: Path, info: dict, db_path: Path, max_linking: int, con: duckdb.DuckDBPyConnection) -> None:
    tmp = db_path.with_suffix(".db.tmp")
    tmp.unlink(missing_ok=True)
    sq = scoredb.create(tmp)

    cur = con.execute("SELECT domain, hc_pos, pr_pos, linking_domains, hosts FROM joined ORDER BY domain")
    stored = 0
    while rows := cur.fetchmany(250_000):
        sq.executemany("INSERT INTO domains VALUES (?, ?, ?, ?, ?)", rows)
        stored += len(rows)
    meta = {
        "release": rel.name,
        "crawls": ",".join(info.get("crawls", [])),
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total_domains": str(info["stats"]["domain"]["nodes"]),
        "max_linking": str(max_linking),
        "stored_domains": str(stored),
    }
    sq.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())
    sq.commit()
    sq.execute("ANALYZE")
    sq.close()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    os.replace(tmp, db_path)  # atomic swap: the API never sees a half-written file
    log(f"  wrote {stored:,} domains to {db_path} ({db_path.stat().st_size / 2**30:.2f} GiB)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--release")
    parser.add_argument("--limit-edges", type=int, help="only count the first N links (trial run)")
    parser.add_argument("--db", help="output path (default: config db_path)")
    parser.add_argument("--memory", default="3GB", help="DuckDB memory cap (default 3GB)")
    parser.add_argument("--force", action="store_true", help="redo every step")
    args = parser.parse_args()

    cfg = load_config()
    rel = find_release(resolve(cfg["data_dir"]), args.release)
    info = json.loads((rel / "graphinfo.json").read_text(encoding="utf-8"))
    total = int(info["stats"]["domain"]["nodes"])
    db_path = resolve(args.db or cfg["db_path"])
    min_linking = int(cfg.get("min_linking_domains", 2))
    log(f"Release {rel.name}: {total:,} domains")

    linking_path = linking_file(rel, args.limit_edges)
    if args.force or not linking_path.exists():
        log("Step 1/3: counting linking domains")
        linking_path = step_linking(rel, total, args.limit_edges)
    max_linking = int(np.load(linking_path, mmap_mode="r").max())

    tmp_dir = rel / "duckdb_tmp"
    con = duckdb.connect(str(rel / "build.duckdb"))
    con.execute(f"SET memory_limit='{args.memory}'")
    con.execute(f"SET temp_directory='{tmp_dir.as_posix()}'")
    con.execute("SET preserve_insertion_order=false")

    log("Step 2/3: joining domains, linking counts and ranks")
    step_join(rel, linking_path, min_linking, con)

    log("Step 3/3: writing SQLite")
    step_export(rel, info, db_path, max_linking, con)

    con.close()
    (rel / "build.duckdb").unlink(missing_ok=True)
    log("Done.")


if __name__ == "__main__":
    main()
