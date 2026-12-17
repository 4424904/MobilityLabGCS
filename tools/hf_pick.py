"""모델 시험용: Hugging Face 저장소에서 GGUF 파일(지정 양자화)을 골라 크기·SHA-256 과 함께 내려받음.
사용: python tools/hf_pick.py <repo 또는 search:검색어> <quant> <저장 폴더>  → 저장 경로를 출력, 정보는 pick.json"""
import json
import pathlib
import sys
import urllib.parse
import urllib.request

HF = "https://huggingface.co"


def api(path):
    return json.load(urllib.request.urlopen(HF + path, timeout=60))


def files(repo):
    try:
        return [s["rfilename"] for s in api(f"/api/models/{repo}").get("siblings", [])]
    except Exception:
        return []


def pick(repo, quant):
    fs = [f for f in files(repo) if f.lower().endswith(".gguf") and quant.lower() in f.lower() and "mmproj" not in f.lower()]
    fs.sort(key=lambda f: (f.count("/"), len(f)))
    return fs[0] if fs else None


def main():
    spec, quant, dest = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3])
    cands = []
    if spec.startswith("search:"):
        q = urllib.parse.quote(spec[7:])
        cands = [m["id"] for m in api(f"/api/models?search={q}&sort=downloads&direction=-1&limit=15")]
    else:
        cands = [spec]
    for repo in cands:
        f = pick(repo, quant)
        if not f:
            continue
        url = f"{HF}/{repo}/resolve/main/{f}"
        req = urllib.request.Request(url, method="HEAD")

        class NoRedir(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        try:
            r = urllib.request.build_opener(NoRedir).open(req, timeout=60)
            h = r.headers
        except urllib.error.HTTPError as e:
            h = e.headers
        info = {"repo": repo, "file": f, "url": url, "size": int(h.get("x-linked-size") or 0),
                "sha256": (h.get("x-linked-etag") or "").strip('"')}
        dest.mkdir(parents=True, exist_ok=True)
        if "--info" in sys.argv:                  # 크기·SHA-256 만 확인 (카탈로그 갱신용, 내려받지 않음)
            print(json.dumps(info, ensure_ascii=False))
            return 0
        out = dest / pathlib.Path(f).name
        urllib.request.urlretrieve(url, out)
        info["downloaded"] = out.stat().st_size
        (dest / "pick.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
        print(out)
        return 0
    print("NOT_FOUND", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
