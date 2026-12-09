"""Source manifest + column-level profile of every input file/sheet.
Writes audit/source_manifest.csv and audit/source_profile.md. Read-only on inputs."""
import csv, hashlib, os, sys, glob, datetime
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw", "original")
# columns whose sample values are never written to the profile (names, contacts, owners, remarks)
PERSONAL = ("name", "email", "e-mail", "mail", "phone", "mobile", "contact", "assigned", "owner", "remark", "note", "linkedin", "caller", "student", "reg", "hr_", "person", "number", "referred", "called", "by")
NULLS = {"", "nan", "none", "-", "—", "na", "n/a", "not available", "not provided", "not publicly available", "not publically avaliable"}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:16]


def frames(path):
    if path.lower().endswith((".jpg", ".jpeg", ".png", ".pdf")):
        return  # images (e.g. screenshots) are hashed and listed; their transcription is profiled instead
    if path.endswith(".csv"):
        yield "(csv)", pd.read_csv(path, dtype=str, keep_default_na=False)
    else:
        x = pd.ExcelFile(path)
        for s in x.sheet_names:
            yield s, pd.read_excel(path, sheet_name=s, dtype=str, header=None).fillna("")


def main():
    mp = os.path.join(ROOT, "audit", "source_manifest.csv")
    # hand-entered columns (received, replaces_or_supplements, owner) survive a rerun
    prev = {r["file"]: r for r in csv.DictReader(open(mp, encoding="utf-8"))} if os.path.exists(mp) else {}
    man, md = [], ["# Source profile", f"Generated {datetime.datetime.now():%Y-%m-%d %H:%M}. Raw headers as found; % = share of rows with a real value.\n"]
    for path in sorted(glob.glob(os.path.join(RAW, "*", "*"))):
        if os.path.basename(path).startswith("."):
            continue
        src = os.path.basename(os.path.dirname(path))
        st = os.stat(path)
        sheets = []
        md.append(f"## {src} / {os.path.basename(path)}\n")
        for name, df in frames(path):
            if name != "(csv)":  # excel read headerless: first non-empty row with >=2 cells is header candidate
                hdr = next((i for i in range(min(10, len(df))) if (df.iloc[i] != "").sum() >= 2), 0)
                df.columns = [str(c) if str(c) else f"col{j}" for j, c in enumerate(df.iloc[hdr])]
                df = df.iloc[hdr + 1:]
            df = df.loc[:, ~pd.Index(df.columns).duplicated()]
            rows = len(df)
            sheets.append(f"{name}:{rows}")
            md.append(f"### {name} — {rows} rows, {df.shape[1]} columns\n")
            md.append("| column | filled % | distinct | examples |\n|---|---|---|---|")
            for c in df.columns:
                v = df[c].astype(str).str.strip()
                real = v[~v.str.lower().isin(NULLS)]
                personal = any(t in str(c).lower() for t in PERSONAL) and not any(t in str(c).lower() for t in ("company", "college", "file", "sheet", "drive", "batch"))
                looks_personal = real.head(200).str.contains(r"@|\d{5}\s?\d{5}|\+91", regex=True).any()
                ex = "(personal data: examples withheld)" if personal or looks_personal else \
                    "; ".join(x[:30].replace("|", "/").replace("\n", " ") for x in real.value_counts().index[:3])
                md.append(f"| {str(c)[:40].replace('|','/')} | {100*len(real)/max(rows,1):.0f} | {real.nunique()} | {ex} |")
            md.append("")
        man.append({"source_type": src, "file": os.path.basename(path), "sha256_16": sha(path), "bytes": st.st_size,
                    "modified": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "sheets_rows": "; ".join(sheets),
                    "received": prev.get(os.path.basename(path), {}).get("received") or datetime.date.today().isoformat(),
                    "replaces_or_supplements": prev.get(os.path.basename(path), {}).get("replaces_or_supplements") or "TO CONFIRM",
                    "owner": prev.get(os.path.basename(path), {}).get("owner") or "TO CONFIRM"})
    os.makedirs(os.path.join(ROOT, "audit"), exist_ok=True)
    with open(os.path.join(ROOT, "audit", "source_manifest.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(man[0])); w.writeheader(); w.writerows(man)
    with open(os.path.join(ROOT, "audit", "source_profile.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print(len(man), "files profiled")


if __name__ == "__main__":
    main()
