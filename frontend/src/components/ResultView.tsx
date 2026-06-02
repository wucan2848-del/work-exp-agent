import { useState } from "react";
import type { AgentResult, KnowledgeItem, SourceBundle, SourceSegment } from "../types";

const labels: Record<string, string> = {
  business_rules: "业务规则层",
  optimization_methods: "优化方法层",
  evaluation: "效果评估层",
  communication: "沟通技巧层",
};

function asItem(x: KnowledgeItem | string): KnowledgeItem {
  if (typeof x === "string") return { text: x, source_index: null, source_quote: "" };
  return x;
}

function SourcePanel({
  source,
  focusIndex,
  onFocus,
  onClearFocus,
}: {
  source: SourceBundle;
  focusIndex: number | null;
  onFocus: (index: number) => void;
  onClearFocus: () => void;
}) {
  const show = (list: SourceSegment[]) =>
    focusIndex ? list.filter((s) => s.index === focusIndex) : list;

  const visible = show(source.segments);

  return (
    <aside className="card source-panel">
      <h2>输入原文</h2>
      {focusIndex ? (
        <p className="muted">
          当前仅显示单元 [S{focusIndex}]。
          <button type="button" className="src-link" onClick={onClearFocus}>
            返回全部单元
          </button>
        </p>
      ) : (
        <p className="muted">点击左侧「查看原文 [Sx]」只显示该知识点对应段落（含图片）。</p>
      )}
      <div className="source-scroll">
        {visible.map((seg) => (
          <div
            key={seg.index}
            id={`src-seg-${seg.index}`}
            className={`source-seg ${focusIndex === seg.index ? "highlight" : ""}`}
          >
            <div className="source-head">
              [S{seg.index}]{seg.label ? ` · ${seg.label}` : ""}
            </div>
            <pre className="source-body">{seg.text}</pre>
            {(seg.images ?? []).map((img) =>
              img.url ? (
                <img key={img.url} src={img.url} alt={img.name || "附图"} className="source-img" />
              ) : null,
            )}
          </div>
        ))}
      </div>
    </aside>
  );
}

export function ResultView({
  result,
  source,
  downloads,
  vectorWarning,
}: {
  result: AgentResult;
  source?: SourceBundle;
  downloads?: { knowledge_docx: string; review_docx: string };
  vectorWarning?: string | null;
}) {
  const [focusIndex, setFocusIndex] = useState<number | null>(null);
  const k = result.knowledge;
  const g = result.growth_review;
  const o = result.optimization;
  const sj = g.structured_json;

  const jumpToSource = (index: number | null) => {
    if (!index) return;
    setFocusIndex(index);
    requestAnimationFrame(() => {
      document.getElementById(`src-seg-${index}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  };

  const renderKnowledgeList = (items: (KnowledgeItem | string)[]) => (
    <ul className="knowledge-list">
      {items.length === 0 ? (
        <li className="muted">（暂无）</li>
      ) : (
        items.map((raw, i) => {
          const item = asItem(raw);
          return (
            <li key={i} className={focusIndex === item.source_index ? "active" : ""}>
              <div className="k-text">{item.text}</div>
              {item.source_index ? (
                <button type="button" className="src-link" onClick={() => jumpToSource(item.source_index)}>
                  查看原文 [S{item.source_index}]
                </button>
              ) : null}
              {item.source_quote ? <div className="k-quote">「{item.source_quote}」</div> : null}
            </li>
          );
        })
      )}
    </ul>
  );

  return (
    <div className="result-root">
      <div className="result-split">
        <div className="result-main">
          <section className="card">
            <h2>一、业务与知识点沉淀</h2>
            {(Object.keys(labels) as (keyof typeof k)[]).map((key) => (
              <div key={key} className="block">
                <h3>{labels[key]}</h3>
                {renderKnowledgeList(k[key] ?? [])}
              </div>
            ))}
          </section>

          <section className="card">
            <h2>二、个人工作内容与成长复盘</h2>
            <div className="block">
              <h3>【1. 今日工作精炼提炼】</h3>
              <p>{g.module1_today_refine || "—"}</p>
            </div>
            <div className="block">
              <h3>【2. 当日复盘 & 核心收获】</h3>
              <p>{g.module2_summary || "—"}</p>
            </div>
            <div className="block">
              <h3>【3. 能力短板 & 待提升拆解】</h3>
              <p>{g.module3_shortage || "—"}</p>
            </div>
            <div className="block">
              <h3>【4. 下一步优化 & 落地建议】</h3>
              <p>{g.module4_suggest || "—"}</p>
            </div>
            <div className="block">
              <h3>【5. 能力标签】</h3>
              <p>{g.module5_tags || "—"}</p>
            </div>
            <div className="block json-block">
              <h3>标准 JSON</h3>
              <pre>{JSON.stringify(sj, null, 2)}</pre>
            </div>
          </section>

          <section className="card">
            <h2>三、工作优化与能力提升建议</h2>
            <div className="block">
              <h3>一、业务知识补充</h3>
              <ol>
                {(o.business_supplements ?? []).map((row, i) => (
                  <li key={i}>
                    <strong>方向：</strong>
                    {row.direction}
                    <br />
                    <strong>落地举例：</strong>
                    {row.example}
                  </li>
                ))}
              </ol>
            </div>
            <div className="block">
              <h3>二、通用能力提升</h3>
              <ol>
                {(o.general_skills ?? []).map((row, i) => (
                  <li key={i}>
                    <strong>领域：</strong>
                    {row.area}
                    <br />
                    <strong>建议：</strong>
                    {row.suggestion}
                    <br />
                    <strong>落地举例：</strong>
                    {row.example}
                  </li>
                ))}
              </ol>
            </div>
          </section>

          {downloads && (
            <section className="card downloads">
              <h2>当日 Word 导出</h2>
              <div className="dl-row">
                <a className="btn secondary" href={downloads.knowledge_docx}>
                  下载：当日知识点沉淀
                </a>
                <a className="btn secondary" href={downloads.review_docx}>
                  下载：职场工作复盘
                </a>
              </div>
            </section>
          )}

          {vectorWarning && <div className="banner warn">向量提示：{vectorWarning}</div>}
        </div>

        {source && source.segments.length > 0 && (
          <SourcePanel
            source={source}
            focusIndex={focusIndex}
            onFocus={setFocusIndex}
            onClearFocus={() => setFocusIndex(null)}
          />
        )}
      </div>
    </div>
  );
}
