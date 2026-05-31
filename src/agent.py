import os
from typing import TypedDict, Annotated, List, Optional
from operator import add
from langgraph.graph import StateGraph, END
from src.tools.rag_retriever import PaginatedRAGRetriever
from src.tools.cag_cache import CAGCacheManager
from src.utils.config import settings
from src.utils.formatters import format_source_url
import requests
import re
import time
from langchain_community.chat_models import ChatDatabricks

class QueryState(TypedDict):
    query: str
    page: int
    documents: Annotated[List, add]
    response: str
    route: str
    use_cag: bool
    sources: List[dict]
    total_results: int
    has_next: bool

def ensure_databricks_schema_exists():
    """Checks if the configured schema exists in Unity Catalog."""
    if not settings.databricks_host or not settings.databricks_token:
        print("Databricks core configurations are missing. Skipping schema verification.")
        return False

    full_schema_name = f"{settings.databricks_catalog}.{settings.databricks_schema}"
    get_url = f"{settings.databricks_host}/api/2.1/unity-catalog/schemas/{full_schema_name}"
    
    headers = {
        "Authorization": f"Bearer {settings.databricks_token}",
        "Content-Type": "application/json"
    }

    try:
        print(f"Checking if schema '{full_schema_name}' exists...")
        get_response = requests.get(get_url, headers=headers, timeout=10)
        
        if get_response.status_code == 200:
            print(f"Schema '{full_schema_name}' verified successfully.")
            return True
        elif get_response.status_code == 404:
            print(f"Schema '{full_schema_name}' not found. Initiating auto-creation...")
            create_url = f"{settings.databricks_host}/api/2.1/unity-catalog/schemas"
            payload = {
                "catalog_name": settings.databricks_catalog,
                "name": settings.databricks_schema,
                "comment": "Automatically generated schema for AI-Powered Search RAG App"
            }
            create_response = requests.post(create_url, json=payload, headers=headers, timeout=10)
            if create_response.status_code == 200:
                print(f"Successfully auto-created schema: {full_schema_name}")
                return True
        return False
    except Exception as e:
        print(f"Error handling Databricks schema auto-provisioning logic: {e}")
        return False

def route_query(state: QueryState):
    """Route to RAG or CAG"""
    cm = CAGCacheManager()
    if state.get("use_cag") and cm.has_cache():
        return {"route": "cag"}
    return {"route": "rag"}

def rag_retrieve(state: QueryState):
    retriever = PaginatedRAGRetriever()
    # Pull a wider candidate pool (k=100) to ensure Notion chunks 
    # aren't squeezed out early by long Google Drive files before the filtering stage
    paginated_result = retriever.retrieve_paginated(state["query"], state["page"], page_size=100)
    return {
        "documents": paginated_result["documents"],
        "total_results": paginated_result["total_results"],
        "has_next": paginated_result["has_next"]
    }

def get_llm():
    """Initializes a managed cloud-hosted LLM via Databricks Foundation Model APIs with auto-failover."""
    raw_model = getattr(settings, "llm_model", "databricks-meta-llama-3-3-70b-instruct")
    
    if "llama-3.1-70b" in raw_model or "llama-3-1-70b" in raw_model:
        clean_model_name = "databricks-meta-llama-3-3-70b-instruct"
    else:
        clean_model_name = raw_model.replace("llama-3-1", "llama-3.1")

    print(f"Connecting to Databricks Model Serving Endpoint: {clean_model_name}")
    
    try:
        return ChatDatabricks(
            endpoint=clean_model_name,
            temperature=0.1,
            max_tokens=1024
        )
    except Exception as e:
        print(f"Primary endpoint initialization failed: {e}. Falling back to default foundation route...")
        return ChatDatabricks(
            endpoint="databricks-meta-llama-3-3-70b-instruct",
            temperature=0.1,
            max_tokens=1024
        )

def call_databricks_llm(prompt: str) -> str:
    """Invokes the cloud model endpoint via the managed chat abstraction layer."""
    try:
        llm = get_llm()
        response = llm.invoke(prompt)
        return response.content
    except Exception as e:
        print(f"Databricks LLM Serving Error: {e}")
        return "Error generating response from Databricks Model Serving."

def cag_generate(state: QueryState):
    response = call_databricks_llm(f"Answer this query using your pre-loaded knowledge: {state['query']}")
    return {"response": response, "sources": [{"type": "cache", "info": "Pre-loaded Knowledge Base"}]}

def list_files_from_delta() -> dict:
    """Queries your Databricks Delta table using the Serverless SQL Execution REST API."""
    unique_docs = {}
    sql_http_path = os.getenv("DATABRICKS_HTTP_PATH") 
    if not settings.databricks_host or not sql_http_path:
        return unique_docs

    warehouse_id = sql_http_path.split("/")[-1]
    url = f"{settings.databricks_host}/api/2.0/sql/statements"
    
    headers = {
        "Authorization": f"Bearer {settings.databricks_token}",
        "Content-Type": "application/json"
    }
    
    query_str = f"""
        SELECT DISTINCT source, title, type 
        FROM {settings.databricks_catalog}.{settings.databricks_schema}.child_chunks_table
    """
    
    payload = {
        "warehouse_id": warehouse_id,
        "catalog": settings.databricks_catalog,
        "schema": settings.databricks_schema,
        "statement": query_str,
        "wait_timeout": "10s"
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=15)
        response.raise_for_status()
        res_json = response.json()
        status = res_json.get("status", {}).get("state")
        
        if status == "SUCCEEDED":
            columns = [col["name"].lower() for col in res_json["manifest"]["schema"]["columns"]]
            data_rows = res_json.get("result", {}).get("data_array", [])
            
            source_idx = columns.index("source")
            title_idx = columns.index("title")
            type_idx = columns.index("type")
            
            for row in data_rows:
                source_val = row[source_idx]
                unique_docs[source_val] = {
                    "title": row[title_idx],
                    "type": row[type_idx]
                }
    except Exception as e:
        print(f"Failed to fetch unique docs from Delta Lake via REST API: {e}")
    return unique_docs

def keyword_search_delta(query: str) -> list:
    """Performs a literal SQL keyword search (LIKE %query%) on the Databricks Delta table."""
    results = []
    sql_http_path = os.getenv("DATABRICKS_HTTP_PATH") 
    if not settings.databricks_host or not sql_http_path or not query:
        return results

    warehouse_id = sql_http_path.split("/")[-1]
    url = f"{settings.databricks_host}/api/2.0/sql/statements"
    
    headers = {
        "Authorization": f"Bearer {settings.databricks_token}",
        "Content-Type": "application/json"
    }
    
    # Escape single quotes for SQL safety
    safe_query = query.replace("'", "''")
    
    # We select unique sources that match the keyword
    # We use MAX(title) and MAX(type) and FIRST(page_content) to get representative data for each source
    query_str = f"""
        SELECT source, MAX(title) as title, MAX(type) as type, FIRST(page_content) as page_content
        FROM {settings.databricks_catalog}.{settings.databricks_schema}.child_chunks_table
        WHERE LOWER(title) LIKE LOWER('%{safe_query}%') 
           OR LOWER(page_content) LIKE LOWER('%{safe_query}%')
        GROUP BY source
        LIMIT 50
    """
    
    payload = {
        "warehouse_id": warehouse_id,
        "catalog": settings.databricks_catalog,
        "schema": settings.databricks_schema,
        "statement": query_str,
        "wait_timeout": "15s"
    }

    try:
        print(f"Executing SQL Keyword Search for: '{query}'...")
        response = requests.post(url, json=payload, headers=headers, timeout=20)
        response.raise_for_status()
        res_json = response.json()
        
        if res_json.get("status", {}).get("state") == "SUCCEEDED":
            columns = [col["name"].lower() for col in res_json["manifest"]["schema"]["columns"]]
            data_rows = res_json.get("result", {}).get("data_array", [])
            
            source_idx = columns.index("source")
            title_idx = columns.index("title")
            type_idx = columns.index("type")
            content_idx = columns.index("page_content")
            
            for row in data_rows:
                results.append({
                    "source": row[source_idx],
                    "title": row[title_idx],
                    "type": row[type_idx],
                    "page_content": row[content_idx]
                })
    except Exception as e:
        print(f"SQL Keyword search error: {e}")
    return results

def generate_final(state: QueryState):
    start_time = time.time()
    query_lower = state["query"].lower()

    # Dynamic document catalog interceptor
    list_keywords = ["how many files", "what files", "list files", "which documents", "show all documents"]
    if any(kw in query_lower for kw in list_keywords):
        unique_docs_info = list_files_from_delta()
        count = len(unique_docs_info)
        if count == 0:
            return {"response": "I don't have access to any documents in the cloud environment yet.", "sources": []}

        doc_list = []
        for src, info in unique_docs_info.items():
            doc_list.append(f"- {info['title']} ({info['type']})")

        response = f"I currently have access to {count} unique cloud documents:\n\n" + "\n".join(doc_list[:20])
        if count > 20:
            response += f"\n\n... and {count - 20} more."
        return {"response": response, "sources": []}

    docs = state.get("documents", [])
    if not docs:
        return {"response": "No relevant documents found in the database store.", "sources": []}

    target_sources = set()
    for d in docs:
        # Fallback Title Extraction
        title = d.metadata.get("title")
        if not title:
            match = re.search(r"^Title:\s*(.*)$", d.page_content, re.MULTILINE)
            title = match.group(1).strip() if match else ""
            
        title_lower = title.lower()
        if not title_lower: 
            continue
            
        title_no_ext = os.path.splitext(title_lower)[0]
        # FIXED: Corrected reversed logic - check both title in query AND query in title
        # REDUCED THRESHOLD: allow shorter title matches
        if (len(title_no_ext) >= 3 and (title_no_ext in query_lower or query_lower in title_no_ext)) or \
           (len(title_lower) >= 3 and (title_lower in query_lower or query_lower in title_lower)):
            target_sources.add(d.metadata.get("source"))

    if target_sources:
        # If we have title matches, prioritize them but don't strictly exclude everything else
        filtered_docs_initial = [d for d in docs if d.metadata.get("source") in target_sources]
        # Supplement with other docs if we have very few title matches
        if len(filtered_docs_initial) < 3:
            filtered_docs_initial.extend([d for d in docs if d.metadata.get("source") not in target_sources])
    else:
        filtered_docs_initial = docs

    keywords = [kw for kw in re.findall(r'\b\w{3,}\b', query_lower)]
    important_docs = []
    
    for d in filtered_docs_initial:
        content_lower = d.page_content.lower()
        
        # Robust Metadata Extraction
        title_meta = d.metadata.get("title")
        if not title_meta:
            t_match = re.search(r"^Title:\s*(.*)$", d.page_content, re.MULTILINE)
            title_meta = t_match.group(1).strip() if t_match else ""
        title_lower = title_meta.lower()
        
        type_meta = d.metadata.get("type")
        if not type_meta:
            if "source type: notion" in content_lower:
                type_meta = "notion"
            elif "source type: drive" in content_lower:
                type_meta = "drive"
            else:
                type_meta = "local"
        type_lower = str(type_meta).lower()
        
        source_lower = str(d.metadata.get("source", "")).lower()
        
        # Calculate Scoring Metrics
        title_matches = sum(5 for kw in keywords if kw in title_lower)  # Even more weight for titles
        content_matches = sum(1 for kw in keywords if kw in content_lower)
        metadata_matches = sum(1 for kw in keywords if kw in source_lower or kw in type_lower)
        
        # CRITICAL BOOST FOR NOTION COLD QUERIES
        if "notion" in type_lower:
            # Boost Notion if keywords are present in title OR content
            if any(kw in title_lower for kw in keywords):
                title_matches += 10
            if any(kw in content_lower for kw in keywords):
                content_matches += 5
                
        total_matches = title_matches + content_matches + metadata_matches
        if total_matches > 0:
            important_docs.append((total_matches, d, title_meta, type_meta))
    
    # ... (after initial document loop where important_docs is populated) ...
    # instead of: important_docs.sort(key=lambda x: x[0], reverse=True)

    # 1. Group chunks by source to calculate aggregate document relevance
    source_relevance = {}
    for score, d, title, s_type in important_docs:
        s_id = d.metadata.get("source")
        if s_id not in source_relevance:
            source_relevance[s_id] = {
                "max_score": 0,
                "total_score": 0,
                "chunks": [],
                "title": title,
                "type": s_type
            }
        source_relevance[s_id]["max_score"] = max(source_relevance[s_id]["max_score"], score)
        source_relevance[s_id]["total_score"] += score
        source_relevance[s_id]["chunks"].append((score, d))

    if not source_relevance:
        return {"response": "No relevant documents found in the database store.", "sources": []}

    # 2. Sort documents by their best chunk score
    sorted_sources = sorted(source_relevance.items(), key=lambda x: x[1]["max_score"], reverse=True)

    # 3. Aggressive Pruning: Only keep documents that are highly relevant compared to the top match
    top_score = sorted_sources[0][1]["max_score"]
    # Threshold: Must be at least 60% as relevant as the top match, or be in the top 2
    selected_sources = []
    for i, (s_id, data) in enumerate(sorted_sources):
        if i == 0 or (data["max_score"] >= top_score * 0.6 and i < 3):
            selected_sources.append((s_id, data))
        else:
            break

    # 4. Flatten selected chunks for context, keeping max 8 chunks total
    filtered_docs = []
    for s_id, data in selected_sources:
        # Sort chunks within the document by score
        data["chunks"].sort(key=lambda x: x[0], reverse=True)
        # Take up to 4 best chunks from each selected document
        for _, chunk_doc in data["chunks"][:4]:
            filtered_docs.append(chunk_doc)
            if len(filtered_docs) >= 8: break
        if len(filtered_docs) >= 8: break

    # 5. Build Final Sources list from ONLY selected documents
    sources_map = {}
    for s_id, data in selected_sources:
        title = data["title"] or "Untitled Document"
        s_type = data["type"] or "unknown"
        url = format_source_url(s_id, s_type, title)

        sources_map[s_id] = {
            "source": s_id, 
            "type": s_type, 
            "title": title, 
            "url": url,
            "snippet": data["chunks"][0][1].page_content[:200] + "..."
        }

    sources = list(sources_map.values())
    
    context_blocks = []
    for d in filtered_docs:
        title = d.metadata.get("title")
        if not title:
            t_match = re.search(r"^Title:\s*(.*)$", d.page_content, re.MULTILINE)
            title = t_match.group(1).strip() if t_match else "Context Document"
        content = d.page_content[:2500] 
        context_blocks.append(f"--- DOCUMENT: {title} ---\n{content}")
    
    context = "\n\n".join(context_blocks)
    
    system_prompt = (
        "You are an expert search assistant. Follow this process to answer:\n\n"
        "1. ANALYSIS: Identify the specific documents and sections relevant to the query.\n"
        "2. ISOLATION: Treat each document as a separate entity. Do NOT mix facts between them.\n"
        "3. ANSWER: Provide a direct, factual answer based ONLY on the provided context. If the answer isn't there, say you don't know.\n"
        "CRITICAL: Do NOT hallucinate."
    )
    
    prompt = f"System: {system_prompt}\n\nContext:\n{context}\n\nQuery: {state['query']}"
    
    llm_start = time.time()
    response = call_databricks_llm(prompt) 
    end_time = time.time()
    print(f"--- Timing: Total Generate={end_time-start_time:.2f}s, Databricks LLM={end_time-llm_start:.2f}s ---")
    
    return {"response": response, "sources": sources}

workflow = StateGraph(QueryState)
workflow.add_node("router", route_query)
workflow.add_node("rag", rag_retrieve)
workflow.add_node("cag", cag_generate)
workflow.add_node("generate", generate_final)

workflow.set_entry_point("router")
workflow.add_conditional_edges("router", lambda s: s["route"], {
    "cag": "cag", 
    "rag": "rag"
})
workflow.add_edge("rag", "generate")
workflow.add_edge("cag", END)
workflow.add_edge("generate", END)

def create_search_agent():
    return workflow.compile()