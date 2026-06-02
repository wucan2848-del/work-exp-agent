import { useCallback, useEffect, useMemo, useState } from "react";
import * as api from "./api";
import type { AgentResult, ChatResponse, HistoryItem, SourceBundle } from "./types";
import { ResultView } from "./components/ResultView";

type Tab = "chat" | "history" | "search";

export default function App() {
  const [tab, setTab] = useState<Tab>("chat");
  const [company, setCompany] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [message, setMessage] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AgentResult | null>(null);
  const [downloads, setDownloads] = useState<ChatResponse["downloads"] | null>(null);
  const [vecWarn, setVecWarn] = useState<string | null>(null);
  const [source, setSource] = useState<SourceBundle | null>(null);
  const [historySource, setHistorySource] = useState<SourceBundle | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [historyResult, setHistoryResult] = useState<AgentResult | null>(null);
  const [historyDetail, setHistoryDetail] = useState<HistoryItem | null>(null);

  const [sq, setSq] = useState("");
  const [sc, setSc] = useState<"business" | "personal">("business");
  const [hits, setHits] = useState<{ document: string; distance: number }[]>([]);

  const loadProfile = useCallback(async () => {
    try {
      const p = await api.getProfile();
      setCompany(p.company);
      setJobTitle(p.job_title);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  const loadHistory = useCallback(async () => {
    const r = await api.listHistory();
    setHistory(r.items);
  }, []);

  useEffect(() => {
    void loadProfile();
    void loadHistory();
  }, [loadProfile, loadHistory]);

  const saveProfile = async () => {
    setError(null);
    try {
      await api.saveProfile(company, jobTitle);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const submit = async () => {
    setError(null);
    setLoading(true);
    setResult(null);
    setSource(null);
    setDownloads(null);
    setVecWarn(null);
    try {
      const r: ChatResponse = await api.sendChat(message, files);
      setResult(r.result);
      setSource(r.source ?? null);
      setDownloads(r.downloads);
      setVecWarn(r.vector_index_warning);
      setMessage("");
      setFiles([]);
      await loadHistory();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const openHistory = async (id: string) => {
    setSelectedId(id);
    setError(null);
    try {
      const row = await api.getHistoryDetail(id);
      setHistoryResult(row.result);
      setHistorySource(row.source ?? null);
      setHistoryDetail(row);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const runSearch = async () => {
    setError(null);
    setHits([]);
    try {
      const r = await api.searchKb(sq, sc);
      setHits(r.hits.map((h) => ({ document: h.document, distance: h.distance })));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const historyByDay = useMemo(() => {
    const m = new Map<string, HistoryItem[]>();
    for (const h of history) {
      const arr = m.get(h.day) ?? [];
      arr.push(h);
      m.set(h.day, arr);
    }
    return [...m.entries()].sort((a, b) => (a[0] < b[0] ? 1 : -1));
  }, [history]);

  return (
    <div className="app">
      <header className="top">
        <div className="brand">
          <div className="logo">WE</div>
          <div>
            <div className="title">工作经验积累 Agent</div>
            <div className="subtitle">业务沉淀 · 复盘结构化 · 双知识库归档</div>
          </div>
        </div>
        <nav className="tabs">
          <button type="button" className={tab === "chat" ? "active" : ""} onClick={() => setTab("chat")}>
            对话沉淀
          </button>
          <button type="button" className={tab === "history" ? "active" : ""} onClick={() => setTab("history")}>
            历史记录
          </button>
          <button type="button" className={tab === "search" ? "active" : ""} onClick={() => setTab("search")}>
            知识库检索
          </button>
        </nav>
      </header>

      <section className="profile-bar">
        <label>
          公司
          <input value={company} onChange={(e) => setCompany(e.target.value)} placeholder="用于上下文与归档" />
        </label>
        <label>
          岗位
          <input value={jobTitle} onChange={(e) => setJobTitle(e.target.value)} placeholder="用于上下文与归档" />
        </label>
        <button type="button" className="btn ghost" onClick={() => void saveProfile()}>
          保存公司与岗位
        </button>
      </section>

      {error && <div className="banner error">{error}</div>}

      {tab === "chat" && (
        <main className="layout">
          <section className="panel chat-panel">
            <h2>当日输入</h2>
            <p className="muted">支持纯文字，或附加 Word（.docx）/ PDF。提交后自动：解析 → 生成三大板块 → 双 Word → 双向量库。</p>
            <textarea
              rows={10}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder="简要描述今日工作、心得、业务要点……"
            />
            <div className="file-row">
              <input
                type="file"
                accept=".docx,.pdf,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                multiple
                onChange={(e) => setFiles(e.target.files ? Array.from(e.target.files) : [])}
              />
              {files.length > 0 && <span className="muted">已选 {files.length} 个文件</span>}
            </div>
            <button type="button" className="btn primary" disabled={loading} onClick={() => void submit()}>
              {loading ? "生成中…" : "提交并生成"}
            </button>
          </section>
          <section className="panel output-panel">
            <h2>输出</h2>
            {!result && <p className="muted">提交后在此查看格式化结果。</p>}
            {result && (
              <ResultView result={result} source={source ?? undefined} downloads={downloads ?? undefined} vectorWarning={vecWarn} />
            )}
          </section>
        </main>
      )}

      {tab === "history" && (
        <main className="layout history-layout">
          <aside className="panel side">
            <h2>按日期</h2>
            <button type="button" className="btn ghost small" onClick={() => void loadHistory()}>
              刷新
            </button>
            <div className="day-list">
              {historyByDay.map(([day, items]) => (
                <div key={day} className="day-group">
                  <div className="day-head">{day}</div>
                  <ul>
                    {items.map((it) => (
                      <li key={it.id}>
                        <button type="button" className={selectedId === it.id ? "link active" : "link"} onClick={() => void openHistory(it.id)}>
                          {it.user_message_preview.slice(0, 40)}
                          {it.user_message_preview.length > 40 ? "…" : ""}
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </aside>
          <section className="panel output-panel">
            {!historyResult && <p className="muted">选择左侧一条记录查看复盘与知识点。</p>}
            {historyResult && historyDetail && (
              <>
                <div className="meta">
                  <span>{historyDetail.day}</span>
                  <span className="muted">{historyDetail.company || "—"}</span>
                  <span className="muted">{historyDetail.job_title || "—"}</span>
                </div>
                <ResultView
                  result={historyResult}
                  source={historySource ?? undefined}
                  downloads={
                    historyDetail.file1 && historyDetail.file2
                      ? {
                          knowledge_docx: `/api/exports/${historyDetail.id}/${historyDetail.file1}`,
                          review_docx: `/api/exports/${historyDetail.id}/${historyDetail.file2}`,
                        }
                      : undefined
                  }
                />
              </>
            )}
          </section>
        </main>
      )}

      {tab === "search" && (
        <main className="panel search-panel">
          <h2>向量知识库检索</h2>
          <p className="muted">业务库与个人复盘库物理隔离，可按需分别检索。</p>
          <div className="search-row">
            <select value={sc} onChange={(e) => setSc(e.target.value as "business" | "personal")}>
              <option value="business">业务知识点库</option>
              <option value="personal">个人复盘沉淀库</option>
            </select>
            <input value={sq} onChange={(e) => setSq(e.target.value)} placeholder="输入检索问题或关键词" />
            <button type="button" className="btn primary" onClick={() => void runSearch()}>
              检索
            </button>
          </div>
          <ol className="hits">
            {hits.map((h, i) => (
              <li key={i}>
                <div className="muted">相似度距离：{h.distance?.toFixed?.(4) ?? h.distance}</div>
                <pre>{h.document}</pre>
              </li>
            ))}
          </ol>
        </main>
      )}

      <footer className="footer muted">本地数据目录：后端 `data/`（SQLite + Chroma + Word）。生产部署请挂载持久卷并配置 CORS。</footer>
    </div>
  );
}
