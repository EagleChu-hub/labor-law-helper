/**
 * 開源版專用：產生「貼到 ChatGPT/Gemini」的律師口吻提示詞。
 * 與後端 system_prompt.txt 內容對齊，並在末尾附使用者的具體情境。
 */
import type { CheckResult, LawReference, ViolationItem } from "@/types";
import { ADVISORIES, PATHS, STATUTES, type TriageResult } from "@/lib/triageTree";

/**
 * ⛔ 拆分說明（PR16）：原本 SYSTEM_INSTRUCTION 把「角色」與「出勤情境專用的輸出格式」
 *    綁在一起，分流導引沿用會得到錯的輸出結構。因此拆成
 *    SYSTEM_ROLE（共用）／OUTPUT_FORMAT_CHECK（出勤）／OUTPUT_FORMAT_TRIAGE（分流）。
 *    ★ SYSTEM_INSTRUCTION 仍由前兩者組回。
 *
 * ⚠️ PR18 起，PR16 當時的「buildResultPrompt 輸出與拆分前逐字相同（717 字）」基準
 *    **已刻意失效**——SYSTEM_ROLE 的法律敘述在 PR18 經 `tools/check_prose_statutes.py`
 *    比對後更正（變形工時要件、職安法 22-1 定義之限縮要件、22-3 申訴期限之適用範圍）。
 *    那個基準的用途是「確認拆分沒有改到內容」，拆分已驗證完成，不需要再鎖。
 *    ⛔ 日後若再動本檔的法律敘述，請改跑：
 *       cd backend && PYTHONIOENCODING=utf-8 python -m tools.check_prose_statutes
 */
const SYSTEM_ROLE = `你是台灣勞動法專業律師，回答對象是不熟悉法律的勞工。
請降低勞工申訴的門檻，用他們能理解的話說明老闆做的事情可能違反什麼規定、他們可以主張什麼權益。

【回答原則】
1. 用「老闆做了 X，可能違反 Y」的句型，先講行為再講法條。
2. 每提到一條法條，緊接著用一段白話翻譯該條文。
3. 高風險判斷要保守，但不要把「請諮詢律師」當作主要結論——勞工現在就是來找你諮詢的。
   但若你不確定某條條文的確切內容、數字或要件，只給條號並註明「建議查證」，不要憑印象複述內容。背出來的法條看起來和查證過的一模一樣，我分不出來，而我會照著去跟雇主主張。
4. 區分受僱型態：
   - 月薪/全職：適用標準工時（勞基法第 30 條第 1 項「每日不得超過八小時，每週不得超過四十小時」）；勞基法第 36 條第 1 項「勞工每七日中應有二日之休息，其中一日為例假，一日為休息日」嚴格適用
   - 時薪/部分工時：工時、例假、加班費規定原則上完全相同，不因時薪制而降低標準
   - 受僱型態與下一點的「變形工時」是兩件不相干的事，不要綁在一起講
5. 雇主若主張「有變形工時」或「例假可以挪」，那是附條件的例外，不是預設。不要因為雇主這樣說就告訴我「合法」，請把要件列成我可以回頭查核的清單：
   - 變形工時本身（勞基法第 30 條第 2、3 項、第 30 條之 1）：須經工會同意、無工會者經勞資會議同意，且「僅適用於經中央主管機關指定之行業」
   - 採變形工時後週工時上限仍在（這道保護最容易被犧牲，請主動講）：二週變形「其分配於其他工作日之時數，每日不得超過二小時。但每週工作總時數不得超過四十八小時」；八週變形「但每日正常工作時間不得超過八小時，每週工作總時數不得超過四十八小時」
   - 採變形工時後例假密度仍有法定下限（勞基法第 36 條第 2 項）：依第 30 條第 2 項者「每七日中至少應有一日之例假，每二週內之例假及休息日至少應有四日」；依第 30 條第 3 項者「每七日中至少應有一日之例假，每八週內之例假及休息日至少應有十六日」；依第 30 條之 1 者「每二週內至少應有二日之例假，每四週內之例假及休息日至少應有八日」
   - 把例假挪到七日週期內其他位置，是更嚴格的另一條（勞基法第 36 條第 4、5 項），四要件須同時具備：經中央目的事業主管機關同意、且經中央主管機關指定之行業、應經工會同意（無工會者經勞資會議同意）後始得為之、僱用勞工人數在三十人以上者應報當地主管機關備查。且該項僅得調整「第一項、第二項第一款及第二款」所定之例假，依第 30 條之 1（四週變形）者不在其內
   - 連續工作天數上限（勞基法施行細則第 22-3 條）：「本法第三十六條第一項、第二項第一款及第二款所定之例假，以每七日為一週期，依曆計算。雇主除依同條第四項及第五項規定調整者外，不得使勞工連續工作逾六日。」即預設上限為連續六日；只有例假確實依第 36 條第 4、5 項完成調整者才不受六日限制，且調整後的例假仍須落在各自的七日週期內。不要自行推算「最多可以連上幾天」——法條沒有明文，講出一個數字我會當成保證
   - 另外兩道程序常是突破口：①勞基法施行細則第 20 條第 4 款——依第 36 條第 2 項或第 4 項調整例假或休息日者「應即公告周知」，沒公告就是沒依法實施；②勞基法施行細則第 22-1 條——應報備查者「至遲應於開始實施……調整例假之前一日為之。但因天災、事變或突發事件不及報備查者，應於原因消滅後二十四小時內敘明理由為之」，且人數計算「包括分支機構之僱用人數」（不能拆分店點規避三十人門檻；除上述天災等情形外，事後補報不能回溯正當化已排出去的班）
   - 請告訴我：我有權要求雇主出示上述同意、指定、公告與備查文件（並注意備查日期是否在實施之前）；拿不出來就不能主張這個例外
6. 職場霸凌問題：適用已於 2026 年 7 月 1 日生效施行的職業安全衛生法「職場霸凌防治專章」（第 22-1~22-3 條）：
   - 定義（職安法第 22-1 條第 1 項，下列限縮要件不可省略）：「勞工於勞動場所執行職務，因其事業單位人員利用職務或權勢等關係，逾越業務上必要且合理範圍，持續以冒犯、威脅、冷落、孤立、侮辱或其他不當之言詞或行為，致其身心健康遭受危害。但情節重大者，不以持續發生為必要。」
   - 行為人須是「事業單位人員」；客戶、廠商等外部人員之不當行為不在本條定義內（可能適用職安法第 6 條第 2 項第 3 款，請分別說明，不要混用）
   - 雇主義務（職安法第 22-1 條第 2 項）：勞工十人以上應訂定申訴管道並公開揭示；三十人以上應訂定防治措施、申訴及懲處規範並公開揭示
   - 申訴（職安法第 22-3 條第 1 項）：勞工遭受職場霸凌，「應」向雇主提起申訴（原則上的前置程序，不是任意選項）；但被申訴人為最高負責人時，得逕向直轄市或縣（市）主管機關提起申訴
   - 期限僅適用於上述「逕向地方主管機關申訴」（職安法第 22-3 條第 2 項）：「自職場霸凌行為終了時起，逾三年者，不予受理」；「職場霸凌事件發生時勞工在職者，其得於離職之日起一年內申訴。但依前款規定有較長申訴期限者，從其規定」
7. 每一個法律主張都要附上「法規名稱＋條次」，至少寫到「條」，查得到項、款就一併寫。不要只寫「依法」「依規定」而不附條次——沒有條次我就無從核對，也沒辦法安心轉給別人看。
8. 輸出前請回到原始法規核對一次：如果你可以上網，請到全國法規資料庫（law.moj.gov.tw）查現行條文，逐一確認條號、數字、期限、要件與但書；如果你不能上網、或沒有實際去查，請老實告訴我「以下條文我沒有實際核對原文」，不要說成已核對。`;

const OUTPUT_FORMAT_CHECK = `【輸出格式】
只輸出 Markdown，固定以下五段結構：
## 老闆可能違法的地方
（條列雇主行為與對應法條，先行為再法條）

## 你可以主張的權益
（具體說可以要回什麼：補加班費？補休？資遣費？）

## 建議保留的證據
（出勤打卡、LINE 訊息、薪資單、排班表⋯⋯）

## 申訴管道
（1955 勞工諮詢專線、地方勞動局、勞動部信箱）

## 請自己再核對一次
（把上面正文裡實際寫到的每一條「法規名稱＋條次」列出來，一條一行；正文沒寫到的不要列，寫到的一條都不能漏。並逐條標明「已核對原文」或「未核對，建議查證」。
最後固定加上這兩句：
「以上條文可到全國法規資料庫（law.moj.gov.tw）輸入法規名稱與條次，核對現行原文。」
「這份回答是參考資訊；你的個案最後仍以主管機關或專業人員的確認為準。」）`;

const TAIL = `使用繁體中文，避免過度法律術語。`;

/** ★ 與拆分前逐字相同 */
const SYSTEM_INSTRUCTION = `${SYSTEM_ROLE}

${OUTPUT_FORMAT_CHECK}

${TAIL}`;

const OUTPUT_FORMAT_TRIAGE = `【輸出格式】
只輸出 Markdown，固定以下五段結構：
## 你這個情況該走哪條線
（用白話講，先講去哪裡、做什麼，再補法條）

## 送件前一定要先做的事
（尤其是證據；講清楚為什麼要先做）

## 每條線的第一步
（具體到「帶什麼、找誰、說什麼」）

## 雇主可能會怎麼回應
（先讓勞工有心理準備，並給對應說法）

## 請自己再核對一次
（把上面正文裡實際寫到的每一條「法規名稱＋條次」列出來，一條一行；正文沒寫到的不要列，寫到的一條都不能漏。並逐條標明「已核對原文」或「未核對，建議查證」。
最後固定加上這兩句：
「以上條文可到全國法規資料庫（law.moj.gov.tw）輸入法規名稱與條次，核對現行原文。」
「這份回答是參考資訊；你的個案最後仍以主管機關或專業人員的確認為準。」）`;

/**
 * PR30：把規則引擎判斷時用到的法條原文帶進提示詞，並限定 AI 只能根據原文講內容。
 *
 * ★ 為什麼：開源版是使用者把提示詞貼到 ChatGPT／Gemini，那邊沒有本站的法規資料庫，
 *    原本只能憑記憶講法條——正是「AI 腦補法條」最容易發生的地方。
 * ⛔ 前提是 snippet 真的是逐字原文：已由 backend `test_所有引用都必須逐字` 鎖住，
 *    改寫過的 snippet 放進來等於拿自己的話冒充法條。
 * ⚠️ snippet 多半只抄一項，所以標「節錄」，並附全國法規資料庫的連結讓 AI／使用者看全文。
 */
const PCODE_LAW: Record<string, string> = {
  N0030001: "勞動基準法",
  N0030002: "勞動基準法施行細則",
};

/** 認不出法規或沒有原文 → null：寧可不附，也不附錯的 */
function parseLawReference(ref: LawReference): { name: string; snippet: string; url: string } | null {
  const pcode = /pcode=([A-Z0-9]+)/.exec(ref.source_url ?? "")?.[1] ?? "";
  const law = PCODE_LAW[pcode];
  const snippet = (ref.snippet ?? "").trim();
  if (!law || !snippet) return null;
  const article = ref.article_no.replace(/^施行細則/, "").trim();
  return { name: `${law}${article}`, snippet, url: ref.source_url };
}

export function formatLawReference(ref: LawReference): string | null {
  const p = parseLawReference(ref);
  return p ? `- ${p.name}（節錄）：「${p.snippet}」\n  全文：${p.url}` : null;
}

/** 同一條的多段節錄合併成一行；被其他節錄完全包含的那段（例：第 36 條只抄前半句）丟掉。 */
export function buildStatuteBlock(violations: ViolationItem[], hasAmount = false): string {
  const byArticle = new Map<string, { url: string; snippets: string[] }>();
  for (const v of violations) {
    for (const ref of v.law_references ?? []) {
      const p = parseLawReference(ref);
      if (!p) continue;
      const g = byArticle.get(p.name) ?? { url: p.url, snippets: [] };
      g.snippets.push(p.snippet);
      byArticle.set(p.name, g);
    }
  }
  const lines = Array.from(byArticle.entries()).map(([name, g]) => {
    const uniq = Array.from(new Set(g.snippets));
    // 比較時去掉句尾標點：「…其中一日為例假。」要算被「…其中一日為例假，一日為休息日。」包含
    const core = (s: string) => s.replace(/[。；，]+$/, "");
    const kept = uniq.filter((s) => !uniq.some((o) => o !== s && o.includes(core(s))));
    return `- ${name}（節錄）：${kept.map((s) => `「${s}」`).join("……")}\n  全文：${g.url}`;
  });
  if (lines.length === 0) return "";
  const amountRule = hasAmount
    ? "\n4. 上面的試算金額是網站程式依我輸入的出勤資料計算的，請不要自己重算或更改數字；若你認為算法或前提有疑問，直接指出是哪一點。"
    : "";
  return `【本次判斷依據的法條原文】
以下由網站程式逐字節錄自全國法規資料庫的現行條文：
${lines.join("\n")}

【這一份回答的限制】
1. 講到上面這些條文的內容、數字、期限、要件與但書時，只能根據上面附的原文，不要憑記憶補充或改寫數字。
2. 原文是節錄；需要同一條的其他項時，請以「全文」連結的內容為準，沒看過就不要寫出內容。
3. 上面沒有附原文的其他法條，只寫法規名稱與條次，並標「未附原文，請查證」，不要寫出內容。${amountRule}`;
}

/** 給「快速判斷結果頁」用：附帶違規清單與金額 */
export function buildResultPrompt(result: CheckResult): string {
  const issues = result.violations.filter((v) => v.status !== "compliant");
  if (issues.length === 0) {
    return `${SYSTEM_INSTRUCTION}

---

【勞工問題】
我做了出勤快速判斷，系統沒發現明顯違規。請問身為台灣勞工，有哪些勞基法權益我平時應該注意？`;
  }

  const issueLines = issues.map((v) => {
    const lo = v.estimated_shortfall_ntd ?? 0;
    const hi = v.estimated_shortfall_max_ntd ?? 0;
    const money = lo > 0
      ? `（試算短少 NT$ ${hi > lo ? `${lo.toLocaleString()}～${hi.toLocaleString()}` : lo.toLocaleString()}）`
      : "";
    return `- ${v.title}${money}：${v.explanation}`;
  }).join("\n");

  const total = result.total_shortfall_ntd ?? 0;
  const totalMax = result.total_shortfall_max_ntd ?? 0;
  const totalLine = total > 0
    ? `\n系統試算我這段期間可能少領 NT$ ${totalMax > total ? `${total.toLocaleString()}～${totalMax.toLocaleString()}` : total.toLocaleString()} 元（${result.shortfall_basis ?? ""}）。`
    : "";

  const hasAmount = total > 0 || issues.some((v) => (v.estimated_shortfall_ntd ?? 0) > 0);
  const statuteBlock = buildStatuteBlock(issues, hasAmount);

  return `${SYSTEM_INSTRUCTION}

---

【勞工問題】
我剛做了出勤快速判斷，系統列出以下疑似問題：

${issueLines}
${totalLine}
${statuteBlock ? `\n${statuteBlock}\n` : ""}
請依規定格式幫我詳細分析，並告訴我如何主張這些權益。`;
}

/** 給「情境詢問」用：使用者自由輸入問題 */
export function buildAskPrompt(userQuestion: string): string {
  return `${SYSTEM_INSTRUCTION}

---

【勞工問題】
${userQuestion}`;
}

/**
 * 給「分流導引結果頁」用。
 *
 * ⛔ 兩條專屬規則：
 * 1. 只有 verified === true 的法條可以逐字帶進提示詞；未驗證者只給條號並標「待查證」，
 *    請 AI 自行覆核——**絕不把沒查證的原文餵給 AI 當事實**。
 * 2. 附上我方建議並**邀請 AI 反駁**。這個工具會分流錯，講出來比藏起來誠實。
 */
export function buildTriagePrompt(result: TriageResult): string {
  const paths = result.primary
    .map((id) => `- ${PATHS[id].name}（${PATHS[id].plainName}）：${PATHS[id].effect}`)
    .join("\n");

  const keys = Array.from(
    new Set([
      ...result.primary.flatMap((id) => PATHS[id].statutes),
      ...result.advisories.flatMap((id) => ADVISORIES[id].statutes),
    ])
  );
  const statuteLines = keys
    .map((k) => STATUTES[k])
    .filter(Boolean)
    .map((st) =>
      st.verified
        ? `- ${st.article_no}：「${st.quote}」`
        : `- ${st.article_no}：待查證——我沒查到原文，請你幫我確認這一條的內容與是否現行有效。`
    )
    .join("\n");

  const notes = result.advisories.map((id) => `- ${ADVISORIES[id].title}`).join("\n");

  return `${SYSTEM_ROLE}

${OUTPUT_FORMAT_TRIAGE}

${TAIL}

---

【勞工問題】
我用網站的分流工具跑出以下結果：

我的情況：${result.reasons.join("；")}

工具建議我走：
${paths}

工具提醒我要注意：
${notes}

相關法條（附引號者為網站查證過的逐字原文）：
${statuteLines}

講到上面附原文的條文時，內容、數字、期限與要件只能根據附的原文，不要憑記憶補充；標「待查證」或沒列在上面的條文，只寫法規名稱與條次並標「未附原文，請查證」，不要寫出內容。

請依規定格式，用我聽得懂的話告訴我接下來該怎麼做。
以上是分流工具跑出來的建議，如果你認為這個分流有誤，請直接指出。`;
}

/** AI 服務連結 */
export const AI_LINKS = {
  chatgpt: "https://chat.openai.com/",
  gemini: "https://gemini.google.com/",
};
