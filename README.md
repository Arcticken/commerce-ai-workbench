# Commerce AI Workbench | 电商 AI 知识库与运营工作台

A full-stack AI operations workbench built with **FastAPI + SQLModel (PostgreSQL) + React (TanStack Router & shadcn/ui)**. Supports private document knowledge base management and streaming RAG Q&A powered by Gemini.

基于 **FastAPI + SQLModel (PostgreSQL) + React (TanStack Router & shadcn/ui)** 构建的全栈 AI 电商运营工作台。支持私有知识库文档解析管理，以及基于 Gemini 的 SSE 流式 RAG 智能问答。

---

## Core Features / 核心功能

- **User Auth & Data Isolation / 鉴权与数据隔离**
  - JWT-based authentication. Every document and chat record is strictly scoped by `owner_id` to prevent unauthorized access (IDOR).
  - 基于 JWT 的用户认证体系，知识库文档与对话记录均通过 `owner_id` 严格隔离，防止横向越权。
- **Knowledge Base Module / 知识库模块**
  - Upload `.txt`, `.md`, and `.pdf` documents (up to 5 MB), extract text automatically via `pypdf` (supporting UTF-8 & GB18030 decoding).
  - 支持上传 `.txt`、`.md`、`.pdf` 文档（最大 5MB），通过 `pypdf` 自动提取正文（兼容 UTF-8 / GB18030 编码）。
  - Paginated metadata listing (`defer` on content column for performance), full-text preview modal, and deletion.
  - 列表分页加载（延迟加载正文字段优化查询性能）、弹窗预览全文与文档删除。
- **AI Operations Assistant / AI 运营助手**
  - Select specific documents or all uploaded documents as RAG context.
  - 支持勾选指定知识库文档或全部文档作为 RAG 问答上下文。
  - Real-time token streaming via **Server-Sent Events (SSE)** using the official `google-genai` SDK (`gemini-3.8-flash`).
  - 基于 **SSE (Server-Sent Events)** 与 `google-genai` SDK 实现打字机式流式输出。
  - Persistent chat history stored in PostgreSQL.
  - 问答历史持久化存储于 PostgreSQL，刷新页面不丢失。
  - **Daily Quota Guard**: Each user gets 20 free queries per day with automatic midnight reset. Requests beyond the quota are blocked with `HTTP 429` before calling the LLM API.
  - **每日额度防刷**：每账号每日 20 次免费提问，跨天自动重置；超额时在调用大模型前直接返回 `HTTP 429` 拦截，防止费用失控。

---

## Tech Stack / 技术栈

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python, FastAPI, SQLModel, SQLAlchemy, Alembic, PostgreSQL, `pypdf`, `google-genai` |
| **Frontend** | React, TypeScript, Vite, TanStack Router, TanStack Query, shadcn/ui, OpenAPI-TS |
| **Infra** | Docker Compose, GitHub Actions CI, Branch Protection & PR Workflow |

---

## Quick Start / 本地快速启动

### 1. Configure Environment / 配置环境变量

```bash
cp .env.example .env
# Fill in your GEMINI_API_KEY and local passwords in .env
# 在 .env 中填入你的 GEMINI_API_KEY 与本地数据库密码
```

### 2. Start Backend & Database / 启动后端与数据库

```bash
docker compose up -d --build
docker compose exec backend alembic upgrade head
```

### 3. Start Frontend / 启动前端

```bash
cd frontend
npm install
npm run dev
```

- Frontend / 前端页面: `http://localhost:5173`
- Swagger API Docs / 接口文档: `http://localhost:8000/docs`

---

## Roadmap / 后续规划

- [x] **V1**: Knowledge Base CRUD, PDF/TXT/MD Extraction, SSE Streaming RAG Chat, Daily Quota Guard
- [ ] **V2**: LangGraph Agent with Tool Calling & Human-in-the-Loop Approval (Order Lookup / Refund Coupon Workflow)
