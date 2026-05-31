# AI-Powered Search RAG (Databricks + Notion + Google Drive)

This project is a high-performance **Retrieval-Augmented Generation (RAG)** system that connects multiple data sources (Notion and Google Drive) with a cloud-native backend on **Databricks**. It features two distinct search modes: **AI Search** (semantic & conversational) and **Universal Search** (literal keyword-based).

## 🚀 Key Features

### 1. AI Search (Semantic & Conversational)
- **Method:** Uses Vector Similarity Search powered by Databricks.
- **How it works:** 
    - Queries are transformed into high-dimensional vectors.
    - Matches the query against document "chunks" indexed in the cloud.
    - Uses a **Parent-Child indexing strategy**: Small chunks are searched for accuracy, but the full parent context is passed to the AI to ensure high-quality answers.
- **Intelligence:** A Conversational Agent (LangGraph) scores results, prunes low-relevance sources, and synthesizes a final answer using **Llama 3.3 70B** on Databricks.

### 2. Universal Search (Literal Keyword Search)
- **Method:** Strict SQL-based keyword matching (`LIKE` queries).
- **How it works:** 
    - Bypasses semantic "hallucinations" by performing a direct lookup in the Databricks Delta Lake table.
    - Only returns files where the exact keyword exists in the Title or Content.
- **Speed:** Leverages Databricks Serverless SQL for near-instant results across massive datasets.

## 📊 Compute & Resource Distribution

| Component / Resource | Hosting Environment | Technology / Identifier | Description & Role |
| :--- | :--- | :--- | :--- |
| **Backend API Server** | Local Machine | FastAPI + Uvicorn | Orchestrates the workflows and coordinates data processing. |
| **Embedding Model** | Local Machine | `all-MiniLM-L6-v2` | Computes vector embeddings for queries in local memory. |
| **Large Language Model (LLM)** | Databricks Cloud | `llama-3.3-70b-instruct` | Remote foundational endpoint for synthesizing answers. |
| **Vector Index Storage** | Databricks Cloud | Databricks Vector Search | Handles semantic vector matching for document shards. |
| **Structured Document Data** | Databricks Cloud | Delta Lake (Unity Catalog) | Base table tracking files, sources, and structural info. |
| **Database Query Engine** | Databricks Cloud | Serverless SQL Warehouse | Executes fast standard SQL operations via REST API. |
| **Orchestration Framework** | Local Machine | LangGraph / LangChain | Manages routing loop states (Router → RAG → Generate). |
| **CAG In-Memory Cache** | Local Machine | Local RAM | Bypassed for cloud routing to prevent local hardware overload. |

## 🛠️ Installation & Setup

### Prerequisites
- Python 3.10+
- Databricks Workspace with Unity Catalog enabled.
- Google Drive API Credentials (`credentials.json`).
- Notion Integration Token.

### Cloning & Running
1. **Clone the repository:**
   ```bash
   git clone <repository-url>
   cd AI-powered-search
   ```

2. **Set up Virtual Environment:**
   ```bash
   python -m venv venv
   source venv/bin/activate  # Windows: .\venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. **Configure Environment Variables:**
   Copy the example environment file and fill in your credentials:
   ```bash
   cp .env.example .env  # Windows: copy .env.example .env
   ```
   Open `.env` and configure the following:
   - `DATABRICKS_HOST`: Your Databricks workspace URL.
   - `DATABRICKS_TOKEN`: Your Personal Access Token.
   - `DATABRICKS_HTTP_PATH`: The HTTP Path of your SQL Warehouse.
   - `NOTION_TOKEN`: Your Notion integration secret.
   - `GOOGLE_DRIVE_CREDENTIALS`: Path to your `credentials.json`.

4. **Launch the API:**
   ```bash
   python main.py
   ```

## 🏗️ Architecture Detail

This project utilizes a **Hierarchical Retrieval** method. During ingestion, documents are split into "Parent" blocks (~2000 chars) and "Child" chunks (~400 chars). 
- **Universal Search** scans the `child_chunks_table` directly using SQL.
- **AI Search** uses the `child_chunks_index` to find specific snippets but retrieves the associated **Parent Content** to give the LLM enough context to answer accurately without losing the "big picture."
