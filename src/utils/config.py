# src/utils/config.py
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional
import os

class Settings(BaseSettings):
    # Databricks Configuration
    databricks_host: Optional[str] = None      # e.g., "https://adb-xxx.azuredatabricks.net"
    databricks_token: Optional[str] = None     # Your Personal Access Token (PAT)
    
    # Delta Table & Vector Search Namespaces
    databricks_catalog: str = "main"
    databricks_schema: str = "compliance_ai"
    
    # Vector Search endpoint name setup in Databricks
    vector_search_endpoint: str = "search_endpoint"
    
    # Paths (Keeping fallback local cache)
    cache_path: str = "data/cache"
    
    # Models
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    llm_model: str = "databricks-meta-llama-3.1-70b-instruct"  # Updated fallback variable
    
    # APIs
    google_drive_credentials: Optional[str] = None
    notion_token: Optional[str] = None
    hf_token: Optional[str] = None
    
    # LangGraph
    recursion_limit: int = 50

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()