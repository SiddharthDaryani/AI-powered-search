# Backend API Guide - CURL Commands

This guide provides examples of how to interact with the AI-Powered Search API endpoints.

## 1. Health Check
Verify if the API and Databricks connection are active.
```bash
curl -X GET "http://127.0.0.1:8000/health"
```

---

## 2. AI Search (Conversational)
Triggers the LangGraph agent for semantic search and AI-generated answers.
```bash
curl -X POST "http://127.0.0.1:8000/search" \
     -H "Content-Type: application/json" \
     -d '{
           "query": "Explain machine learning algorithms",
           "page": 1,
           "use_cag": false
         }'
```

---

## 3. Universal Search (Literal Keyword)
Performs a fast SQL-based keyword search across titles and content.
```bash
curl -X GET "http://127.0.0.1:8000/files/search?query=RTX"
```

---

## 4. Document Ingestion
Ingests data from Notion or Google Drive into the Databricks Delta table and syncs the Vector Index.

### Notion Ingestion
```bash
curl -X POST "http://127.0.0.1:8000/ingest" \
     -H "Content-Type: application/json" \
     -d '{
           "sourcetype": "notion",
           "sourcepath": "your_notion_page_id_here",
           "build_cag": false
         }'
```

### Google Drive Ingestion (Folder)
```bash
curl -X POST "http://127.0.0.1:8000/ingest" \
     -H "Content-Type: application/json" \
     -d '{
           "sourcetype": "drive",
           "sourcepath": "your_google_drive_folder_id",
           "build_cag": false
         }'
```

### Google Drive Ingestion (Specific File IDs)
```bash
curl -X POST "http://127.0.0.1:8000/ingest" \
     -H "Content-Type: application/json" \
     -d '{
           "sourcetype": "drive",
           "sourcepath": "id1,id2,id3",
           "build_cag": false
         }'
```

---

## 5. Listing Available Documents
This is handled internally by the AI search when you ask questions like "What files do you have?". You can also see unique sources in your Databricks Catalog UI.
