"""Salvage a truncated multi-member cells.jsonl.gz + dedupe raw, streaming.

Usage: python salvage_cells.py <prefix>
Backs up originals to <prefix>_cells.jsonl.gz.bak / <prefix>_raw.jsonl.bak,
rewrites cells gz with unique records from ALL gzip members (scanning for
member boundaries after truncated members), drops raw ok-docs whose cells
are missing so fetch resume refetches them. Low memory: hash set only.
"""
import sys, os, json, gzip, zlib, hashlib, shutil

prefix = sys.argv[1]
cells_path = f"{prefix}_cells.jsonl.gz"
raw_path = f"{prefix}_raw.jsonl"
shutil.copyfile(cells_path, cells_path + ".bak")
shutil.copyfile(raw_path, raw_path + ".bak")
data = open(cells_path, "rb").read()

# candidate member offsets: gzip magic occurrences
offs = []
i = 0
while True:
    j = data.find(b"\x1f\x8b\x08", i)
    if j < 0:
        break
    offs.append(j)
    i = j + 1
if not offs or offs[0] != 0:
    offs = [0] + offs

seen = set()
cell_ids = set()
n = 0
out = gzip.open(cells_path + ".tmp", "wt", encoding="utf-8")
for k, off in enumerate(offs):
    # decompress from off to EOF; a truncated member yields partial output,
    # a valid later member yields its full output (unused_data ignored here
    # because next candidate offsets are also tried; dedupe handles overlap)
    d = zlib.decompressobj(31)
    try:
        buf = d.decompress(data[off:]) + d.flush()
    except Exception:
        # partial: feed in chunks until error
        d = zlib.decompressobj(31)
        chunks = []
        try:
            for s in range(off, len(data), 1 << 20):
                chunks.append(d.decompress(data[s:s + (1 << 20)]))
        except Exception:
            pass
        buf = b"".join(chunks)
    for line in buf.split(b"\n"):
        line = line.strip()
        if not line:
            continue
        try:
            x = json.loads(line)
        except Exception:
            continue
        h = hashlib.sha256(
            json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).digest()
        if h in seen:
            continue
        seen.add(h)
        cell_ids.add(str(x.get("announcement_id")))
        out.write(line.decode("utf-8") + "\n")
        n += 1
out.close()
os.replace(cells_path + ".tmp", cells_path)

kept = 0
s = set()
dropped = []
with open(raw_path + ".tmp", "w", encoding="utf-8") as f:
    for line in open(raw_path, encoding="utf-8"):
        r = json.loads(line)
        i = str(r.get("announcement_id"))
        if i in s:
            continue
        s.add(i)
        if r.get("extract_status") == "ok" and i not in cell_ids:
            dropped.append(i)
            continue
        f.write(line if line.endswith("\n") else line + "\n")
        kept += 1
os.replace(raw_path + ".tmp", raw_path)
print(f"cells uniq {n} cell_ids {len(cell_ids)} raw kept {kept} "
      f"dropped {len(dropped)} {dropped[:10]}")
