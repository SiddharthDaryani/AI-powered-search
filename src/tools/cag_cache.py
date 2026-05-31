# src/tools/cag_cache.py
from src.utils.config import settings
import os

class CAGCacheManager:
    def __init__(self):
        # If we are using a managed Databricks cloud endpoint, bypass the local hardware factory entirely
        if "databricks" in settings.llm_model.lower():
            self.llm = None
        else:
            # Lazy import: Only loads into memory if we are running a local model setup
            from src.models.llm_factory import HybridLLM
            self.llm = HybridLLM(settings.llm_model)
    
    def build_cache(self, knowledge_docs: list):
        """Preload static knowledge into KV cache in-memory"""
        if "databricks" in settings.llm_model.lower():
            print("CAG local cache preloading skipped: utilizing cloud-served Databricks LLM infrastructure.")
            return
            
        if not knowledge_docs:
            print("No documents provided for CAG cache.")
            return
            
        from src.models.llm_factory import HybridLLM
        knowledge_text = "\n\n".join([
            f"Source: {doc.metadata.get('source', 'unknown')}\n{doc.page_content}" 
            for doc in knowledge_docs
        ])
        prompt = f"<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n\nYou are a helpful assistant with the following knowledge base:\n{knowledge_text}<|eot_id|>"
        
        if self.llm:
            self.llm.preload_cache(prompt)
    
    def has_cache(self):
        if "databricks" in settings.llm_model.lower():
            return False
        return self.llm is not None and self.llm.kv_cache is not None