"""
只重爬指定法規、就地替換 raw_chunks_cache.json 裡那幾部的條文（PR29）。

★ 為什麼不直接跑 data/build_index.py：
   build_index 會重爬**所有**來源、重算向量索引（需要 chromadb、sentence-transformers），
   任何一個來源斷線都會連帶影響。修一部法規不該冒整份語料庫的風險。

用法：
    cd backend
    PYTHONIOENCODING=utf-8 python -m tools.refresh_statutes 勞工保險條例 性別平等工作法 性騷擾防治法

規則：
- 只認 statute_fetcher.LAWS 裡有的法規名稱（官方來源），其他一律拒絕。
- 任一部抓到 0 條 → 整批放棄，快取不動（exit 2）。
- 會印出每部法規「替換前 → 替換後」筆數；**筆數變少是預期內的**
  （例：性別平等工作法 84 → 50，因為移除了混進來的 34 條性騷擾防治法），請人工確認。
- 新條文放在舊條文原本的位置；新增的法規接在最後一部官方法規之後。

⚠️ 本機的 ChromaDB 向量索引不會跟著更新（雲端沒有 ChromaDB，只讀這份快取）。
   本機要同步向量搜尋時再跑 build_index。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
CACHE = os.path.join(BASE, "data", "raw_chunks_cache.json")


def _law(c: dict):
    return (c.get("metadata") or {}).get("law_name")


def replace_laws(old: list, fresh: dict) -> list:
    """fresh：{law_name: [chunk, ...]}。回傳新的 chunk 清單（純函數，方便測試）。"""
    out, placed = [], set()
    last_official = -1
    for c in old:
        law = _law(c)
        if law in fresh:
            if law not in placed:
                out.extend(fresh[law])
                placed.add(law)
            continue
        out.append(c)
        if "law.moj.gov.tw" in (c.get("source_url") or ""):
            last_official = len(out) - 1
    tail = [c for law, chunks in fresh.items() if law not in placed for c in chunks]
    return out[: last_official + 1] + tail + out[last_official + 1:]


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from data.crawlers.statute_fetcher import LAWS, StatuteFetcher

    names = argv if argv is not None else sys.argv[1:]
    by_name = {l["name"]: l for l in LAWS}
    unknown = [n for n in names if n not in by_name]
    if not names or unknown:
        print(f"⛔ 請指定 statute_fetcher.LAWS 裡的法規名稱。不認得：{unknown or '（未指定）'}")
        return 2

    fetcher = StatuteFetcher()
    fresh = {}
    for n in names:
        chunks = [c.__dict__ for c in fetcher._fetch_law(by_name[n])]
        if not chunks:
            print(f"⛔ {n} 抓到 0 條，整批放棄，快取不動。")
            return 2
        fresh[n] = chunks

    with open(CACHE, encoding="utf-8") as f:
        old = json.load(f)
    new = replace_laws(old, fresh)

    for n in names:
        before = sum(1 for c in old if _law(c) == n)
        print(f"  {n}：{before} → {len(fresh[n])}")
    print(f"  總筆數：{len(old)} → {len(new)}")

    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump(new, f, ensure_ascii=False, indent=2)
    print("已寫入快取。請接著跑：python -m tools.check_corpus_freshness")
    return 0


if __name__ == "__main__":
    sys.exit(main())
