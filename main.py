from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
import uvicorn
import os
import re
from typing import List, Optional

# Load environment variables
load_dotenv()

from src.agent import create_search_agent
from src.graphs.ingestion_graph import ingestion_graph
from src.tools.cag_cache import CAGCacheManager
from src.utils.config import settings
from src.tools.rag_retriever import PaginatedRAGRetriever
from src.utils.formatters import format_source_url, create_highlighted_snippet

app = FastAPI(title="AI-Powered Search API")

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, replace with your frontend URL
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Agent
search_agent = create_search_agent()

class QueryRequest(BaseModel):
    query: str
    page: int = 1
    use_cag: bool = False

class IngestRequest(BaseModel):
    sourcetype: str
    sourcepath: str
    build_cag: bool = False

@app.get("/health")
async def health():
    return {"status": "OK", "model": settings.llm_model}

# FIXED: Changed endpoint path from "/query" to "/search" to fix the frontend 404 error
@app.post("/search")
async def query_endpoint(request: QueryRequest):
    """
    Feature 1: Interactive QnA / Conversational Search Agent Layer (LangGraph)
    """
    try:
        inputs = {
            "query": request.query,
            "page": request.page,
            "use_cag": request.use_cag,
            "documents": [],
            "response": "",
            "route": "",
            "sources": [],
            "total_results": 0,
            "has_next": False
        }
        result = search_agent.invoke(inputs)
        return {
            "query": result["query"],
            "response": result["response"],
            "sources": result["sources"],
            "pagination": {
                "current_page": request.page,
                "total_results": result.get("total_results", 0),
                "has_next": result.get("has_next", False)
            }
        }
    except Exception as e:
        print(f"Query Execution Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/ingest")
async def ingest_endpoint(request: IngestRequest):
    try:
        inputs = {
            "source_type": request.sourcetype,
            "source_path": request.sourcepath,
            "documents": [],
            "status": "initiated"
        }
        result = ingestion_graph.invoke(inputs)
        
        if request.build_cag and result.get("documents"):
            print("Building CAG In-Memory KV Cache...")
            cm = CAGCacheManager()
            cm.build_cache(result["documents"])
            
        return {
            "status": "Success",
            "source_type": request.sourcetype,
            "documents_loaded": len(result.get("documents", [])),
            "graph_status": result.get("status")
        }
    except Exception as e:
        print(f"Ingestion Execution Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/files/search")
async def search_files_endpoint(query: str = Query(..., min_length=2)):
    """
    Feature 2: Independent metadata and content endpoint for searching indexed files.
    Now uses literal SQL keyword matching to avoid vector search hallucinations.
    """
    try:
        from src.agent import keyword_search_delta
        
        # 1. Perform literal SQL keyword search
        search_results = keyword_search_delta(query)
        
        seen_urls = set()
        results_list = []
        
        def extract_clean_title(doc_title, source_id, content):
            # Prioritize the title from DB
            if doc_title and not doc_title.strip().startswith("http") and \
               not re.match(r'^[a-f0-9]{32}$', str(doc_title).replace('-', '').lower()):
                return doc_title.strip()
                
            # Content Parsing Fallback
            lines = [l.strip() for l in content.split("\n") if l.strip()]
            for line in lines:
                clean_line = re.sub(r'^(Title:\s*|#+\s*)', '', line).strip()
                if clean_line and len(clean_line) > 2 and not clean_line.lower().startswith("source type:") and \
                   not re.match(r'^[a-f0-9]{32}$', clean_line.replace('-', '').lower()):
                    return clean_line[:100]
                    
            return os.path.basename(source_id) or "Untitled Document"

        for res in search_results:
            source_id = res["source"]
            s_type = res["type"]
            title = extract_clean_title(res["title"], source_id, res["page_content"])
            source_url = format_source_url(source_id, s_type, title)
            
            if source_url not in seen_urls:
                snippet = create_highlighted_snippet(res["page_content"] or "", query)
                
                # Strict verification for match type
                is_title_match = query.lower() in title.lower()
                
                results_list.append({
                    "url": source_url,
                    "title": title,
                    "type": s_type,
                    "match_type": "title" if is_title_match else "content",
                    "snippet": snippet
                })
                seen_urls.add(source_url)

        return {
            "query": query,
            "results": results_list,
            "total": len(results_list)
        }
    except Exception as e:
        print(f"File search error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
