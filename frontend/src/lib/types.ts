// ---------- Repo ----------

export type RepoStatus = "pending" | "indexing" | "ready" | "failed";

export interface Repo {
  id: string;
  git_url: string;
  name: string;
  status: RepoStatus;
  chunk_count: number;
  file_count: number;
  edge_count?: number;
  last_commit_sha?: string | null;
  error: string;
  created_at: string | null;
  updated_at: string | null;
  /** Filled only in the list of repos. */
  last_chat_title: string | null;
}

export interface RepoFile {
  path: string;
  /** The first few functions and classes of the file. */
  symbols: string[];
  symbol_count: number;
}

/** A function or class in the film: its file and lines. v, o and g are known only after the embed step. */
export interface FilmPieceData {
  f: number;
  /** First and last line, counted from 1. */
  s: number;
  e: number;
  n: string;
  /** "c" for a class. */
  k: string;
  /** Direction by meaning, place on the globe and group. */
  v?: [number, number, number];
  o?: [number, number, number];
  g?: number;
}

/** A function that holds the repo together. The symbol can be "Class.method". */
export interface MainPart {
  file: string;
  symbol: string;
}

/** A file as a building: path, number of lines, and [indent, length] of every line. */
export interface CityFile {
  p: string;
  n: number;
  L: [number, number][];
}

/** What the backend knows so far for the film of a repo. Any part can be missing. */
export interface FilmData {
  files?: CityFile[];
  pieces?: FilmPieceData[];
  /** Pairs of neighbours on the globe. */
  net?: [number, number][];
  /** A piece and the pieces most like it, each with its likeness. */
  near?: [number, [number, number][]][];
  /** Caller, called piece, times. */
  edges?: [number, number, number][];
  /** Pieces whose calls are worth following. */
  chain?: number[];
}

export interface User {
  id: string;
  name: string;
  email: string;
  avatar_url: string | null;
}

// ---------- Query ----------

export interface Citation {
  file: string;
  start_line: number;
  end_line: number;
  symbol: string;
}

export interface ContextChunk {
  file: string;
  start_line: number;
  end_line: number;
  language: string;
  symbol: string;
  kind: string;
  chunk_type?: "code" | "documentation" | "config" | "generated" | string;
  code: string;
  score: number;
  sources: string[];
}

// ---------- Phase 2 W4: Conversations ----------

export type ConversationMode = "rag" | "agent";

export interface ConversationOut {
  id: string;
  repo_id: string;
  title: string;
  mode: ConversationMode;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConvMessageOut {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  contexts?: ContextChunk[];
  confidence?: number | null;
  confidence_label?: string | null;
  interrupted?: boolean;
  step_count?: number | null;
  created_at: string;
}

export interface ConversationWithMessages extends ConversationOut {
  messages: ConvMessageOut[];
}

// ---------- Phase 2 W3: Query streaming ----------

/** One line that a step found. For callers and calls, text is the name of the function. */
export interface PreviewLine {
  file: string;
  line: number | null;
  text: string;
}

/** The lines of a file that match a search. */
export interface SceneFile {
  file: string;
  lines: number[];
}

/** A piece of code that a step looked at: its first lines with their numbers. */
export interface ScenePiece {
  file: string;
  start: number;
  end: number;
  name: string;
  /** For a caller the line that calls, which is also the first line of code. */
  line: number | null;
  code: [number, string][];
}

/** What a step looked at, for the animation. For callers and calls the first piece is the function itself. */
export interface StepScene {
  files: SceneFile[];
  pieces: ScenePiece[];
}

/** One step of the agent, sent when it is finished. */
export interface AgentStep {
  number: number;
  action: string;
  detail: string;
  found: string;
  seconds: number;
  /** At most 7 lines; empty when nothing was found or the call was a repeat. */
  preview?: PreviewLine[];
  /** Missing with an older backend. */
  scene?: StepScene;
}

/** How an agent run ended, sent once after its last step. */
export interface AgentResult {
  stopped: string;
  steps: number;
  seconds: number;
  fallback: boolean;
}

export type QueryStreamEventType =
  | "meta"
  | "meta_update" // confidence and label replaced after the answer (null hides the badge)
  | "token"
  | "replace" // full answer text with citations fixed, sent once after the last token
  | "status"
  | "agent_step" // carries the AgentStep fields
  | "agent_done" // carries the AgentResult fields
  | "error"
  | "done"
  | "rate_limit";

export interface QueryStreamEvent extends Partial<AgentStep>, Partial<AgentResult> {
  type: QueryStreamEventType;
  /** Emitted once before tokens start — contains citations + full context chunks */
  citations?: Citation[];
  contexts?: ContextChunk[];
  confidence?: number | null;
  confidence_label?: string | null;
  rewritten_queries?: string[];
  /** Emitted for each LLM output token */
  text?: string;
  /** Emitted on server-side error */
  content?: string;
  /** Emitted when Groq rate limit is hit — seconds until retry is allowed */
  retry_after?: number;
  code_chunks_found?: boolean;
  retrieval_signal?: string;
}

// ---------- UI state ----------

export type MessageRole = "user" | "assistant" | "error" | "rate_limit";

export interface ChatMessage {
  id: string;
  role: MessageRole;
  content: string;
  citations?: Citation[];
  contexts?: ContextChunk[];
  /** Phase 2 W3: true while the RAG stream is actively receiving tokens */
  streaming?: boolean;
  /** The text has been replaced by its final version */
  replaced?: boolean;
  /** Best rerank score [0..1]; null for overviews and refusals */
  confidence?: number | null;
  confidence_label?: string | null;
  /** follow-up question rewritten from chat history */
  rewritten_queries?: string[];
  /** Agent steps in the order they arrived; not saved with the conversation */
  agent_steps?: AgentStep[];
  /** How the agent run ended; not saved with the conversation */
  agent_result?: AgentResult;
  /** Number of agent steps saved with the answer */
  step_count?: number | null;
  /** Rate limit — seconds until Groq allows a retry */
  retry_after?: number;
  /** The conversation ended before an assistant response was saved. */
  responseInterrupted?: boolean;
  /** The saved assistant response was interrupted before completion. */
  interrupted?: boolean;
  timestamp: Date;
}
