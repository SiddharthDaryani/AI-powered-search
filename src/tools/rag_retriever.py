# src/tools/rag_retriever.py
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import DatabricksVectorSearch
from databricks.vector_search.client import VectorSearchClient
from langchain.docstore.document import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from src.utils.config import settings
import torch
import os
import requests
import re

class PaginatedRAGRetriever:
    _instance = None
    _embeddings = None
    _vectorstore = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super(PaginatedRAGRetriever, cls).__new__(cls)
        return cls._instance

    def __init__(self):
        if self._vectorstore is not None:
            return

        device = "cuda" if torch.cuda.is_available() else "cpu"
        
        # 1. Embeddings (Cached globally)
        if PaginatedRAGRetriever._embeddings is None:
            PaginatedRAGRetriever._embeddings = HuggingFaceEmbeddings(
                model_name=settings.embedding_model,
                model_kwargs={'device': device}
            )
        self.embeddings = PaginatedRAGRetriever._embeddings
        
        # 2. Databricks Vector Search Client Connection
        self.vsc = VectorSearchClient(
            workspace_url=settings.databricks_host,
            personal_access_token=settings.databricks_token
        )
        
        self.index_name = f"{settings.databricks_catalog}.{settings.databricks_schema}.child_chunks_index"
        
        try:
            print("Attempting to connect to Databricks Vector Search Index...")
            managed_index = self.vsc.get_index(
                endpoint_name=os.getenv("VECTOR_SEARCH_ENDPOINT", "search_endpoint"),
                index_name=self.index_name
            )
            
            PaginatedRAGRetriever._vectorstore = DatabricksVectorSearch(
                index=managed_index,
                text_column="page_content",
                embedding=self.embeddings,
                columns=["id", "source", "type", "title", "parent_content"]
            )
            self.vectorstore = PaginatedRAGRetriever._vectorstore
            print("Successfully linked Vector Search Index.")
        except Exception as e:
            print(f"\n⚠️ Notice: Vector Index not found or active yet ({e}).")
            print("Vector search queries will be unavailable until the index is created in the UI.")
            self.vectorstore = None
        
        # 3. Hierarchical Splitters
        self.parent_splitter = RecursiveCharacterTextSplitter(chunk_size=2000, chunk_overlap=200)
        self.child_splitter = RecursiveCharacterTextSplitter(chunk_size=400, chunk_overlap=40)

    def _ensure_schema_exists(self):
        sql_http_path = os.getenv("DATABRICKS_HTTP_PATH")
        if not settings.databricks_host or not sql_http_path:
            print("Databricks configurations are missing. Skipping schema validation step.")
            return

        warehouse_id = sql_http_path.split("/")[-1]
        url = f"{settings.databricks_host}/api/2.0/sql/statements"
        
        headers = {
            "Authorization": f"Bearer {settings.databricks_token}",
            "Content-Type": "application/json"
        }
        
        query_str = f"CREATE SCHEMA IF NOT EXISTS {settings.databricks_catalog}.{settings.databricks_schema}"
        
        payload = {
            "warehouse_id": warehouse_id,
            "catalog": settings.databricks_catalog,
            "statement": query_str,
            "wait_timeout": "15s"
        }

        try:
            print(f"Validating schema existence for target namespace: '{settings.databricks_schema}'...")
            response = requests.post(url, json=payload, headers=headers, timeout=20)
            response.raise_for_status()
            res_json = response.json()
            
            status = res_json.get("status", {}).get("state")
            if status == "SUCCEEDED":
                print(f"Databricks Schema '{settings.databricks_catalog}.{settings.databricks_schema}' is verified and ready.")
            else:
                print(f"Schema instantiation returned unexpected processing state: {status}")
        except Exception as e:
            print(f"Schema auto-creation pipeline step encountered an exception: {e}")

    def add_documents(self, documents):
        if not documents:
            return
            
        self._ensure_schema_exists()
        
        processed_records = []
        for doc in documents:
            source_id = doc.metadata.get("source", "unknown")
            s_type = doc.metadata.get("type", "local")
            
            # FIXED: Enhanced fallbacks to capture structural headers if title is empty or a UUID string
            title = doc.metadata.get("title")
            # Improved UUID check: hex chars only (32)
            if not title or re.match(r'^[a-f0-9]{32}$', str(title).replace('-', '').lower()):
                lines = [l.strip() for l in doc.page_content.split("\n") if l.strip()]
                found_title = False
                for line in lines:
                    clean_line = re.sub(r'^(Title:\s*|#+\s*)', '', line).strip()
                    # Skip strings that look like UUIDs even in content
                    if clean_line and len(clean_line) > 2 and not clean_line.lower().startswith("source type:") and \
                       not re.match(r'^[a-f0-9]{32}$', clean_line.replace('-', '').lower()):
                        title = clean_line[:100]
                        found_title = True
                        break
                if not found_title:
                    title = doc.metadata.get("db_title") or os.path.basename(source_id) or "Untitled Document"

            parents = self.parent_splitter.split_documents([doc])
            for p_idx, parent in enumerate(parents):
                parent_id = f"{source_id}_p{p_idx}"
                children = self.child_splitter.split_documents([parent])
                
                for c_idx, child in enumerate(children):
                    chunk_text = child.page_content
                    # CRITICAL: Prepend title to EVERY chunk to ensure similarity search finds it via title keywords
                    if f"Title: {title}" not in chunk_text:
                        chunk_text = f"Title: {title}\n{chunk_text}"
                        
                    vector = self.embeddings.embed_query(chunk_text)
                    
                    processed_records.append({
                        "id": f"{parent_id}_c{c_idx}",
                        "source": str(source_id),
                        "type": str(s_type),
                        "title": str(title),
                        "page_content": chunk_text,
                        "parent_content": parent.page_content,
                        "embedding": vector
                    })

        self._insert_records_into_delta(processed_records)
        self._trigger_index_sync()

    def _trigger_index_sync(self):
        """Manually trigger a sync of the Vector Search Index to ensure Notion docs are available immediately."""
        try:
            print(f"Triggering manual sync for Vector Search Index: {self.index_name}...")
            # We use the REST API directly as the SDK might not have a simple 'sync' method for managed indexes
            url = f"{settings.databricks_host}/api/2.0/vector-search/indexes/{self.index_name}/sync"
            headers = {
                "Authorization": f"Bearer {settings.databricks_token}",
                "Content-Type": "application/json"
            }
            response = requests.post(url, headers=headers, timeout=15)
            if response.status_code == 200:
                print("Vector Search Index sync triggered successfully.")
            else:
                print(f"Index sync trigger returned status: {response.status_code} - {response.text}")
        except Exception as e:
            print(f"Failed to trigger Vector Search Index sync: {e}")

    def _insert_records_into_delta(self, records: list):
        sql_http_path = os.getenv("DATABRICKS_HTTP_PATH")
        if not sql_http_path or not records:
            return

        warehouse_id = sql_http_path.split("/")[-1]
        url = f"{settings.databricks_host}/api/2.0/sql/statements"
        
        headers = {
            "Authorization": f"Bearer {settings.databricks_token}",
            "Content-Type": "application/json"
        }
        
        table_path = f"{settings.databricks_catalog}.{settings.databricks_schema}.child_chunks_table"
        
        create_table_sql = f"""
        CREATE TABLE IF NOT EXISTS {table_path} (
            id STRING, source STRING, type STRING, title STRING, page_content STRING, parent_content STRING, embedding ARRAY<FLOAT>
        ) USING DELTA TBLPROPERTIES (delta.enableChangeDataFeed = true);
        """
        
        values_strings = []
        for r in records:
            clean_content = r['page_content'].replace("'", "''")
            clean_parent = r['parent_content'].replace("'", "''")
            clean_title = r['title'].replace("'", "''")
            
            vector_sql_str = f"ARRAY({', '.join(map(str, r['embedding']))})"
            values_strings.append(f"('{r['id']}', '{r['source']}', '{r['type']}', '{clean_title}', '{clean_content}', '{clean_parent}', {vector_sql_str})")
            
        insert_sql = f"INSERT INTO {table_path} VALUES {', '.join(values_strings)};"

        try:
            print(f"Provisioning updated table layout to catalog: {table_path}...")
            requests.post(url, json={"warehouse_id": warehouse_id, "statement": create_table_sql}, headers=headers, timeout=15)
            
            print(f"Inserting {len(records)} granular chunk variants with calculated vector coordinates to Delta Lake table...")
            res = requests.post(url, json={"warehouse_id": warehouse_id, "statement": insert_sql}, headers=headers, timeout=20)
            res.raise_for_status()
            print("Delta records append tracking step finalized successfully.")
        except Exception as e:
            print(f"Failed to synchronize documents to back-end Delta structure store: {e}")

    def list_unique_documents(self):
        from src.agent import list_files_from_delta
        return list_files_from_delta()

    def retrieve_paginated(self, query: str, page: int = 1, page_size: int = 5):
        if not self.vectorstore:
            print("Search attempted before Vector Index was synchronized.")
            return {"documents": [], "total_results": 0, "page": page, "page_size": page_size, "has_next": False}

        try:
            # FIXED: Increased candidate window pool target size from k=100 to k=200
            # This allows Notion page variants to pass into similarity aggregation layers reliably.
            results = self.vectorstore.similarity_search(query=query, k=200)
        except Exception as e:
            print(f"Databricks Vector search retrieval query threw an exception: {e}")
            return {"documents": [], "total_results": 0, "page": page, "page_size": page_size, "has_next": False}

        source_groups = {}
        for doc in results:
            source = doc.metadata.get("source", "unknown")
            parent_text = doc.metadata.get("parent_content", doc.page_content)
            
            if source not in source_groups:
                source_groups[source] = {
                    "metadata": doc.metadata,
                    "chunks": []
                }
            if parent_text not in source_groups[source]["chunks"]:
                source_groups[source]["chunks"].append(parent_text)

        unique_results = []
        for source, data in source_groups.items():
            merged_content = "\n\n[... CONTINUITY GAP ...]\n\n".join(data["chunks"])
            merged_doc = Document(page_content=merged_content, metadata=data["metadata"])
            unique_results.append(merged_doc)

        total_results = len(unique_results)
        start_idx = (page - 1) * page_size
        paginated_docs = unique_results[start_idx : start_idx + page_size]

        return {
            "documents": paginated_docs,
            "total_results": total_results,
            "page": page,
            "page_size": page_size,
            "has_next": (start_idx + page_size) < total_results
        }