"""
語料庫新鮮度檢核（PR29）：把 raw_chunks_cache.json 逐條拿去跟全國法規資料庫的「現行條文」比。

★ 為什麼要有這支：
   「把官方最新條文餵給 AI、限制只能根據它回答」只解決了一半——
   **如果餵進去的那份本身就過期或標錯，AI 會非常有自信地引用錯的東西**。
   PR29 第一次跑就抓到三件事：
     ① 勞工保險條例停在舊版（官方 115/01/21 已修正，第 29 條少了貸款專戶的文字）
     ② 34 條《性騷擾防治法》被 GitHub 匯入器標成《性別平等工作法》
     ③ 已刪除條文被 PR28 的核對清單標成 ✅

用法：
    cd backend
    PYTHONIOENCODING=utf-8 python -m tools.check_corpus_freshness           # 全部
    PYTHONIOENCODING=utf-8 python -m tools.check_corpus_freshness 勞工保險條例

exit code：0 = 全部一致；1 = 有差異；2 = 抓不到官方頁或解析失敗（⛔ 不可當成通過）。

⛔ 本工具需要連網。網路失敗一律 exit 2，**絕不印「一致」**——沉默的通過比大聲的誤報危險（CLAUDE.md ㉚）。
"""
import html as _html
import json
import os
import re
import sys
import time
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS = os.path.join(BASE, "data", "raw_chunks_cache.json")
LIST_URL = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode={pcode}"

# (語料庫 law_name, 官方 pcode, 本站刻意只收的條號上限；None = 應收全部)
# ⚠️ pcode 要對：PR29 前 check_prose_statutes 曾把勞資爭議處理法寫成 N0050001（那是勞工保險條例）。
LAWS = [
    ("勞動基準法", "N0030001", None),
    ("勞動基準法施行細則", "N0030002", None),
    ("職業安全衛生法", "N0060001", None),
    ("職場霸凌防治措施準則", "N0060085", None),
    ("地方主管機關受理最高負責人職場霸凌事件申訴處理辦法", "N0060086", None),
    ("勞動事件法", "B0010064", None),
    ("勞資爭議處理法", "N0020007", None),
    ("勞工保險條例", "N0050001", None),
    ("就業保險法", "N0050021", None),
    ("就業服務法", "N0090001", None),
    ("勞工退休金條例", "N0030020", None),
    ("性別平等工作法", "N0030014", None),
    ("性騷擾防治法", "D0050074", None),
    ("工會法", "N0020001", None),
    ("團體協約法", "N0020006", None),
    ("勞工職業災害保險及保護法", "N0050031", None),
    ("民法", "B0000001", 152),  # 本站刻意只收總則編（含第 125～152 條消滅時效）
]

DELETED = "（刪除）"

_ROW_RE = re.compile(
    # ⚠️ col-no 裡可能先有附件圖示（<i class="fa fa-paperclip">…<span>本條文有附件</span>）再接 <a>，
    #    PR29 第一版寫成「col-no 後面緊接 <a>」，結果把勞工保險條例第 34 條整條漏掉、誤報「本站多」。
    r'<div class="col-no">(?:(?!</div>).)*?<a[^>]*>([^<]+)</a>.*?<div class="col-data">(.*?)</div>\s*</div>\s*</div>',
    re.S,
)
_NORM_RE = re.compile(r"[\s　，。、；：「」『』（）()〔〕\-－．.,;:]")
# GitHub 匯入的條文尾巴會黏下一個章節標題：「…應以最低額為準。第 一 節 自然人」
# 標題的特徵是「第」與數字、章節字之間有空白；法條內文寫「第一項」不會有空白。
_TRAIL_HEADING_RE = re.compile(
    r"(?:\s*第\s+[一二三四五六七八九十百]+\s+[編章節款目]\s*[^\s，。；第]*)+\s*$"
)
_LEAD_PREFIX_RE = re.compile(r"^(?:【[^】]*】)?.*?第\s*[0-9]+(?:\s*-\s*[0-9]+)?\s*條：")
_LEAD_CAPTION_RE = re.compile(r"^（(?:[^（）]|（[^（）]*）){1,40}）")  # 民法的條旨「（法源）」


def norm(s: str) -> str:
    return _NORM_RE.sub("", s)


def art_key(label: str) -> str:
    return re.sub(r"[^0-9\-]", "", label.replace("之", "-").replace(" ", ""))


class ParseError(Exception):
    pass


def parse_official(page: str) -> dict:
    """
    官方 LawAll 頁 → {條號: 原文}；已刪除的條文值為 DELETED。
    ⛔ 涵蓋率自檢：解析出的條數必須等於頁面上 col-no 的個數，否則 raise ParseError
       ——解析器漏條會變成「本站多」「本站缺」的假警報，或更糟，把真差異藏起來。
    """
    rows = _ROW_RE.findall(page)
    declared = page.count('<div class="col-no">')
    if len(rows) != declared:
        raise ParseError(f"頁面有 {declared} 個條號，只解析出 {len(rows)} 條")
    out = {}
    for no, body in rows:
        text = _html.unescape(re.sub(r"<[^>]+>", "", body)).strip()
        out[art_key(no)] = DELETED if norm(text) == norm(DELETED) else text
    return out


def corpus_body(text: str) -> str:
    """去掉語料庫的「【章】某法第 N 條：」前綴與尾巴黏到的章節標題。"""
    t = _LEAD_PREFIX_RE.sub("", text, count=1)
    return _TRAIL_HEADING_RE.sub("", t).strip()


def _same(official: str, mine: str) -> bool:
    a = norm(official)
    if a == norm(mine):
        return True
    m = _LEAD_CAPTION_RE.match(mine)
    return bool(m) and not official.startswith("（") and a == norm(mine[m.end():])


def _in_scope(art: str, upto) -> bool:
    return upto is None or int(art.split("-")[0]) <= upto


def compare(official: dict, mine: dict, upto=None) -> list:
    """
    official：{條號: 原文或 DELETED}
    mine：{條號: [語料庫內文, ...]}（同一條號可能有多筆——那本身就是問題）
    回傳 [(類別, 條號, 說明)]，空清單 = 一致。
    """
    problems = []
    for art, texts in mine.items():
        if len(set(norm(t) for t in texts)) > 1:
            problems.append(("重複", art, f"同一條號存了 {len(texts)} 筆不同內容，可能混入了別部法規"))
            continue
        t = texts[0]
        if art not in official:
            problems.append(("本站多", art, "官方查無此條號"))
        elif official[art] == DELETED:
            if norm(t) != norm(DELETED):
                problems.append(("已刪除", art, "官方已刪除，本站仍有條文內容"))
        elif norm(t) == norm(DELETED):
            problems.append(("內文不同", art, "本站記為刪除，官方仍有條文"))
        elif not _same(official[art], t):
            problems.append(("內文不同", art, f"官方：{official[art][:40]}…／本站：{t[:40]}…"))
    for art, text in official.items():
        if art not in mine and text != DELETED and _in_scope(art, upto):
            problems.append(("本站缺", art, "官方有此條，本站沒有"))
    return problems


def load_corpus(path: str = CORPUS) -> dict:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    out: dict = {}
    for r in data:
        if r.get("doc_type") not in ("statute", "enforcement_rule"):
            continue
        law = (r.get("metadata") or {}).get("law_name")
        art = art_key(r.get("article_no") or "")
        if law and art:
            out.setdefault(law, {}).setdefault(art, []).append(corpus_body(r.get("text", "")))
    return out


def fetch(pcode: str) -> str:
    req = urllib.request.Request(LIST_URL.format(pcode=pcode), headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8")


def _modified_date(page: str) -> str:
    m = re.search(r"修正日期[：:]\s*</th>\s*<td[^>]*>\s*([^<]+)", page) \
        or re.search(r"公布日期[：:]\s*</th>\s*<td[^>]*>\s*([^<]+)", page)
    return m.group(1).strip() if m else "?"


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    only = set((argv if argv is not None else sys.argv[1:]))
    corpus = load_corpus()
    total, failed = 0, False
    for law, pcode, upto in LAWS:
        if only and law not in only:
            continue
        try:
            page = fetch(pcode)
            official = parse_official(page)
        except Exception as e:
            print(f"⛔ {law}（{pcode}）抓取失敗：{e}")
            failed = True
            continue
        if not official:
            print(f"⛔ {law}（{pcode}）官方頁解析出 0 條——網站可能改版，本工具已失效")
            failed = True
            continue
        mine = corpus.get(law, {})
        if not mine:
            print(f"⚠️ {law}：本站語料庫沒有這部法規（官方 {len(official)} 條）")
            total += 1
            continue
        probs = compare(official, mine, upto)
        total += len(probs)
        mark = "✅" if not probs else "❌"
        print(f"{mark} {law}：官方最新修正 {_modified_date(page)}｜官方 {len(official)} 條、本站 {len(mine)} 條｜差異 {len(probs)}")
        for kind, art, why in probs[:15]:
            print(f"     [{kind}] 第 {art} 條：{why}")
        if len(probs) > 15:
            print(f"     ……另 {len(probs) - 15} 筆")
        time.sleep(0.5)
    print("=" * 60)
    if failed:
        print("⛔ 有法規抓不到或解析失敗，本次結果不完整，不可當成通過。")
        return 2
    print(f"差異合計 {total} 筆")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
