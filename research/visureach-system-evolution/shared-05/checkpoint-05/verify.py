"""Check the published, redacted results with the Python standard library."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median

ROOT = Path(__file__).resolve().parent


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    with (ROOT / "windows.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    data = json.loads((ROOT / "receipts.json").read_bytes())
    expected = ["MME16", "MME18", "MME20"]
    assert len(rows) == 6 and list(data["videos"]) == expected
    cases = ROOT.parent / "cases.json"
    sources = json.loads(cases.read_bytes()) if cases.exists() else None
    for n, sample in enumerate(expected):
        info = data["videos"][sample]
        if sources:
            assert info["source"] == sources[sample]["fields"]["source_sha256"]
        assert info["proof_s"] > 0 and len(info["verified"]) == 4
        for j, row in enumerate(rows[2*n:2*n+2]):
            assert row["video"] == sample
            ids = [int(row["frame1"]), int(row["frame2"])]
            pts = [int(row["pts1"]), int(row["pts2"])]
            assert 0 <= ids[0] < ids[1] < info["frames"] and pts[0] < pts[1]
            png = [row["verified_png1"], row["verified_png2"]]
            attachments = [row["attachment1"], row["attachment2"]]
            assert all(re.fullmatch("[0-9a-f]{64}", h) for h in png + attachments)
            assert png == info["verified"][2*j:2*j+2]
            for mode in ("old", "proof", "new"):
                assert len(info[mode]) == 4
                first, repeat = info[mode][2*j:2*j+2]
                assert first["repeat"] is False and repeat["repeat"] is True
                assert repeat["decodes"] == 0
                for result in (first, repeat):
                    assert (result["ids"], result["pts"]) == (ids, pts)
                    assert result["window"] == row["window"] and result["wall_s"] > 0
                    assert result["hashes"] == attachments
                if mode != "proof":
                    assert first["wall_s"] == float(row[mode+"_s"])
                    assert repeat["wall_s"] == float(row[mode+"_repeat"])
                    assert first["decodes"] == int(row[mode+"_decode"])
                if mode == "old":
                    assert first["decodes"] > ids[-1]
                    continue
                e = first["event"]
                assert e["kind"] == "native_seek" and e["reject"] is None
                assert e["requested"] == 2 and 1 <= e["windows"] <= 8
                assert e["decoded"] + e["png_decoded"] == first["decodes"]
                for key, cap in (("decoded","frame_cap"), ("packets","packet_cap"),
                                 ("png_decoded","png_frame_cap"), ("png_packets","png_packet_cap")):
                    assert 0 < e[key] <= e[cap]
                if mode == "new":
                    assert (e["decoded"], e["png_decoded"]) == (int(row["witness"]), int(row["png"]))
    for mode in ("old", "new"):
        waits = [float(r[mode+"_s"]) for r in rows]
        frames = sum(int(r[mode+"_decode"]) for r in rows)
        print(mode, f"median {median(waits):.2f}s, total {sum(waits):.2f}s, {frames:,} decodes")
    print("PASS: 6 window pairs, 12 attachment hashes, 12 verified source hashes")
    print("CSV SHA-256", sha256((ROOT/"windows.csv").read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
