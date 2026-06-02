export type StructuredJson = {
  refine: string;
  summary: string;
  shortage: string;
  suggest: string;
  tags: string[];
};

export type KnowledgeItem = {
  text: string;
  source_index: number | null;
  source_quote: string;
};

export type AgentResult = {
  knowledge: {
    business_rules: KnowledgeItem[];
    optimization_methods: KnowledgeItem[];
    evaluation: KnowledgeItem[];
    communication: KnowledgeItem[];
  };
  growth_review: {
    module1_today_refine: string;
    module2_summary: string;
    module3_shortage: string;
    module4_suggest: string;
    module5_tags: string;
    structured_json: StructuredJson;
  };
  optimization: {
    business_supplements: { direction: string; example: string }[];
    general_skills: { area: string; suggestion: string; example: string }[];
  };
};

export type SourceImage = {
  file?: string;
  name?: string;
  url?: string;
};

export type SourceSegment = {
  index: number;
  label?: string;
  text: string;
  images?: SourceImage[];
};

export type SourceBundle = {
  segments: SourceSegment[];
  full_text: string;
};

export type ChatResponse = {
  session_id: string;
  day: string;
  result: AgentResult;
  source?: SourceBundle;
  downloads: { knowledge_docx: string; review_docx: string };
  vector_index_warning: string | null;
};

export type HistoryItem = {
  id: string;
  day: string;
  created_at: string;
  company: string | null;
  job_title: string | null;
  user_message_preview: string;
  export_dir: string;
  file1: string | null;
  file2: string | null;
  source?: SourceBundle;
  result?: AgentResult;
};
