# ingestion_graph.py
from langgraph.graph import StateGraph, END
from typing import TypedDict, List
from src.tools.loaders import load_documents
from src.tools.rag_retriever import PaginatedRAGRetriever

class IngestionState(TypedDict):
    source_type: str
    source_path: str
    documents: List
    status: str

def load_docs(state: IngestionState):
    docs = load_documents(state["source_type"], state["source_path"])
    return {"documents": docs, "status": "loaded"}

def embed_docs(state: IngestionState):
    retriever = PaginatedRAGRetriever()
    # This now prepares data schemas to sync with your managed Delta Table
    retriever.add_documents(state["documents"])
    return {"status": "embedded"}

workflow = StateGraph(IngestionState)
workflow.add_node("load", load_docs)
workflow.add_node("embed", embed_docs)
workflow.set_entry_point("load")
workflow.add_edge("load", "embed")
workflow.add_edge("embed", END)

ingestion_graph = workflow.compile()