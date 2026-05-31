# src/tools/loaders.py
from langchain_community.document_loaders import DirectoryLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from notion_client import Client
from langchain.docstore.document import Document
from src.utils.config import settings
import os
import re

def load_documents(source_type: str, path_or_id: str):
    """Load from local, Drive, or Notion - returns RAW docs for Parent-Child indexing"""
    docs = []
    if source_type == "local":
        loader = DirectoryLoader(path_or_id, glob="**/*.md")
        docs = loader.load()
        for doc in docs:
            doc.metadata["type"] = "local"
    
    elif source_type == "drive":
        from langchain_community.document_loaders import GoogleDriveLoader
        import traceback
        
        try:
            ids = [i.strip() for i in path_or_id.split(",")]
            token_path = os.path.join(os.path.dirname(settings.google_drive_credentials or "."), "token.json")
            
            if len(ids) > 1:
                loader = GoogleDriveLoader(
                    file_ids=ids,
                    credentials_path=settings.google_drive_credentials,
                    token_path=token_path
                )
            else:
                loader = GoogleDriveLoader(
                    folder_id=ids[0],
                    credentials_path=settings.google_drive_credentials,
                    token_path=token_path
                )
            docs = loader.load()
            for doc in docs:
                doc.metadata["type"] = "drive"
        except Exception as e:
            print(f"CRITICAL ERROR in GoogleDriveLoader: {e}")
            traceback.print_exc()
            raise e
    
    elif source_type == "notion":
        docs = load_notion_pages(path_or_id)
    
    else:
        return []
        
    # UNIFIED POST-PROCESSING: Ensure clean string structure and inject header context
    processed_docs = []
    for doc in docs:
        # Clean stray vertical whitespace artifacts
        content_body = re.sub(r'\n{3,}', '\n\n', doc.page_content.strip())
        if not content_body:
            continue

        title = doc.metadata.get("title")
        if not title:
            source = doc.metadata.get("source", "Untitled")
            title = os.path.basename(source)
            doc.metadata["title"] = title
        
        # Absolute structural enforcement: Prepend Title block so Vector Engine indexes content accurately
        clean_title = title.strip()
        doc.page_content = f"Title: {clean_title}\nSource Type: {doc.metadata.get('type', 'unknown')}\n\n{content_body}"
        processed_docs.append(doc)
            
    return processed_docs

def load_notion_pages(path_or_id: str):
    """Custom Notion loader for Page IDs or Database IDs"""
    notion = Client(auth=settings.notion_token)
    documents = []
    
    ids = [i.strip() for i in path_or_id.split(",")]
    
    for x_id in ids:
        try:
            # Try parsing as a single page target
            page_meta = notion.pages.retrieve(x_id)
            props = page_meta.get("properties", {})
            title = "Untitled Page"
            for p_name, p_val in props.items():
                if p_val.get("type") == "title" and p_val.get("title"):
                    title = p_val["title"][0].get("plain_text", "Untitled Page")
                    break
            
            blocks = notion.blocks.children.list(x_id).get('results', [])
            content = ""
            for block in blocks:
                content += extract_block_text(block) + "\n"
            
            # Auto-extract title string from top header if default title is invalid or matching a hash ID
            is_id_like = re.match(r'^[a-f0-9-]{32,}$', title.replace('-', ''))
            if (title == "Untitled Page" or "untitled" in title.lower() or is_id_like or len(title) > 80) and content.strip():
                lines = [l.strip() for l in content.split("\n") if l.strip()]
                if lines:
                    first_line = re.sub(r'^#+\s*', '', lines[0]).strip()
                    if first_line and len(first_line) > 2:
                        title = first_line[:100]
            
            if content.strip():
                doc = Document(
                    page_content=content.strip(),
                    metadata={"source": x_id, "type": "notion", "title": title}
                )
                documents.append(doc)
            
            # If the direct text content block comes up empty, look for child data frameworks
            else:
                try:
                    response = notion.databases.query(database_id=x_id, page_size=50)
                    db_meta = notion.databases.retrieve(x_id)
                    db_title = db_meta.get("title", [{}])[0].get("plain_text", "Untitled DB")
                    
                    for page in response['results']:
                        p_content = ""
                        p_props = page.get("properties", {})
                        p_title = "Untitled Page"
                        
                        for p_name, p_val in p_props.items():
                            if p_val.get("type") == "title" and p_val.get("title"):
                                p_title = p_val["title"][0].get("plain_text", "Untitled Page")
                                break
                        
                        p_blocks = notion.blocks.children.list(page['id']).get('results', [])
                        for b in p_blocks:
                            p_content += extract_block_text(b) + "\n"

                        is_p_id_like = re.match(r'^[a-f0-9-]{32,}$', p_title.replace('-', ''))
                        if (p_title == "Untitled Page" or "untitled" in p_title.lower() or is_p_id_like) and p_content.strip():
                            lines = [l.strip() for l in p_content.split("\n") if l.strip()]
                            if lines:
                                potential_title = re.sub(r'^#+\s*', '', lines[0]).strip()[:100]
                                if potential_title:
                                    p_title = potential_title
                        
                        if db_title and db_title != "Untitled DB" and db_title not in p_title:
                            if len(p_title) < 15 or "page" in p_title.lower():
                                p_title = f"{db_title} - {p_title}"
                        
                        if p_content.strip():
                            doc = Document(
                                page_content=p_content.strip(),
                                metadata={"source": page['id'], "type": "notion", "title": p_title, "db_title": db_title}
                            )
                            documents.append(doc)
                except Exception:
                    pass
        except Exception as e:
            print(f"Error loading Notion ID {x_id}: {e}")
            
    # Set standard explicit flag identifiers on items 
    for d in documents:
        d.metadata["type"] = "notion"
    return documents

def extract_block_text(block):
    """Extract text from various Notion block types with consistent formatting space"""
    b_type = block['type']
    if b_type in ['paragraph', 'heading_1', 'heading_2', 'heading_3', 'bulleted_list_item', 'numbered_list_item', 'to_do', 'quote', 'callout', 'code', 'toggle']:
        rich_text = block[b_type].get('rich_text', [])
        text = ' '.join([t['plain_text'] for t in rich_text]).strip()
        if not text:
            return ""
        if b_type == 'heading_1': return f"\n# {text}\n"
        if b_type == 'heading_2': return f"\n## {text}\n"
        if b_type == 'heading_3': return f"\n### {text}\n"
        if b_type == 'bulleted_list_item': return f"* {text}"
        if b_type == 'numbered_list_item': return f"1. {text}"
        if b_type == 'to_do': 
            checked = "[x]" if block['to_do'].get('checked') else "[ ]"
            return f"{checked} {text}"
        if b_type == 'callout': return f"> {text}"
        if b_type == 'code': return f"```\n{text}\n```"
        if b_type == 'toggle': return f"v {text}"
        return f"{text}\n"
    return ""