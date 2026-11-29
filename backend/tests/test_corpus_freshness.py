"""
PR29：語料庫新鮮度檢核。
⛔ 每一類差異都有反向鎖——故意餵壞資料，確認工具真的會叫。
   本工具第一版就有一個解析 bug（附件圖示讓第 34 條整條漏掉），是實際跑才發現的，
   所以解析器本身也要鎖。
不連網：官方頁用最小的 HTML 片段模擬。
"""
import json

import pytest

from domain.rag.citation_checker import extract_citations
from tools.check_corpus_freshness import (
    DELETED, ParseError, compare, corpus_body, load_corpus, parse_official,
)
from tools.refresh_statutes import replace_laws


def _row(no, body, clip=False):
    icon = '<i class="fa fa-paperclip"></i><span class="sr-only">本條文有附件</span> ' if clip else " "
    return (f'<div class="row"><div class="col-no">{icon}<a href="x&flno={no}">第 {no} 條</a></div>'
            f'<div class="col-data"><div class="law-article"><div class="line-0000">{body}</div></div>\n</div></div>')


def _page(*rows):
    return "<html>" + "".join(rows) + "</html>"


# ── 解析器 ──

def test_解析_含附件圖示的條文不可漏掉():
    off = parse_official(_page(_row("33", "甲。"), _row("34", "乙。", clip=True), _row("35", "丙。")))
    assert set(off) == {"33", "34", "35"}


def test_解析_已刪除條文():
    assert parse_official(_page(_row("8", "（刪除）"))) == {"8": DELETED}


def test_反向鎖_解析條數與頁面條號數不符就要報錯():
    page = _page(_row("1", "甲。")) + '<div class="col-no">壞掉的列</div>'
    with pytest.raises(ParseError):
        parse_official(page)


# ── 比對 ──

def test_一致時回報零差異():
    assert compare({"1": "勞工保險之財務，由中央政府負最後支付責任。"},
                   {"1": ["勞工保險之財務，由中央政府負最後支付責任。"]}) == []


def test_語料庫格式差異不可誤報():
    # 「【章】某法第 N 條：」前綴、尾巴黏的章節標題、民法條旨（含巢狀括號）都不是內容差異
    body = corpus_body("【總則】民法第 66 條：（物之意義（一）－不動產）稱不動產者，謂土地及其定著物。第 二 節 法人")
    assert compare({"66": "稱不動產者，謂土地及其定著物。"}, {"66": [body]}) == []


def test_反向鎖_內文過期要報():
    p = compare({"29": "…或申請第六十七條第一項第四款之貸款者…"}, {"29": ["…者…"]})
    assert [k for k, _, _ in p] == ["內文不同"]


def test_反向鎖_一個字不同也要報():
    p = compare({"77": "依其年齡及身分"}, {"77": ["依其年齡及身份"]})
    assert [k for k, _, _ in p] == ["內文不同"]


def test_反向鎖_同條號混入別部法規要報():
    p = compare({"1": "為保障工作權之性別平等"},
                {"1": ["為保障工作權之性別平等", "為防治性騷擾及保護被害人之權益"]})
    assert [k for k, _, _ in p] == ["重複"]


def test_反向鎖_本站缺條與多條都要報():
    p = compare({"1": "甲", "2": "乙"}, {"1": ["甲"], "99": ["丙"]})
    assert sorted(k for k, _, _ in p) == ["本站多", "本站缺"]


def test_反向鎖_官方已刪除本站仍有內容要報():
    assert [k for k, _, _ in compare({"8": DELETED}, {"8": ["舊條文內容"]})] == ["已刪除"]


def test_已刪除且本站也記為刪除不算差異():
    assert compare({"8": DELETED}, {"8": ["（刪除）"]}) == []


def test_刻意只收部分條文的法規不報缺條():
    assert compare({"1": "甲", "200": "乙"}, {"1": ["甲"]}, upto=152) == []


# ── 真實語料庫（不連網）──

def test_真實語料庫_同一法規同一條號只能有一份內容():
    for law, arts in load_corpus().items():
        for art, texts in arts.items():
            assert len(set(texts)) == 1, f"{law}第{art}條存了 {len(texts)} 份不同內容"


def test_真實語料庫_性騷擾防治法獨立收錄():
    corpus = load_corpus()
    assert len(corpus["性騷擾防治法"]) == 34
    assert not any("為防治性騷擾及保護被害人之權益" in t[0] for t in corpus["性別平等工作法"].values())


# ── 核對清單（PR28）對已刪除條文 ──

def test_反向鎖_已刪除條文不可標成found():
    cites = extract_citations("依勞工退休金條例第 22 條。")
    assert [c["status"] for c in cites] == ["deleted"]


# ── 就地替換 ──

def test_就地替換只動指定法規且保留位置():
    old = [
        {"metadata": {"law_name": "甲法"}, "source_url": "https://law.moj.gov.tw/a", "text": "甲1"},
        {"metadata": {"law_name": "乙法"}, "source_url": "https://github.com/x", "text": "乙舊1"},
        {"metadata": {"law_name": "乙法"}, "source_url": "https://github.com/x", "text": "混入的丙法"},
        {"metadata": {"law_name": "丁法"}, "source_url": "https://github.com/x", "text": "丁1"},
    ]
    new = replace_laws(old, {
        "乙法": [{"metadata": {"law_name": "乙法"}, "source_url": "https://law.moj.gov.tw/b", "text": "乙新1"}],
        "丙法": [{"metadata": {"law_name": "丙法"}, "source_url": "https://law.moj.gov.tw/c", "text": "丙1"}],
    })
    assert [c["text"] for c in new] == ["甲1", "丙1", "乙新1", "丁1"]
    assert json.dumps(new, ensure_ascii=False).count("混入的丙法") == 0
