import { useState, useEffect } from 'react'
import { Search, ToggleLeft, ToggleRight, BookOpen, ExternalLink, Loader2, Database, LayoutPanelLeft, FileText, Sparkles, Hash } from 'lucide-react'
import { motion } from 'framer-motion'
import ReactMarkdown from 'react-markdown'
import axios from 'axios'
import notionIcon from './assets/notion-png/notion.png'
import driveIcon from '../drive-logo/Google-Drive.png'

// API base URL
const API_URL = 'http://localhost:8000'

function App() {
  const [activeTab, setActiveTab] = useState('ai') // 'ai' or 'files'
  const [query, setQuery] = useState('')
  const [useCag, setUseCag] = useState(false)
  const [isSearching, setIsSearching] = useState(false)
  const [searchResult, setSearchResult] = useState(null)
  const [fileResults, setFileResults] = useState(null)
  const [error, setError] = useState(null)

  const handleSearch = async (e) => {
    if (e) e.preventDefault()
    if (!query.trim()) return

    setIsSearching(true)
    setError(null)
    
    try {
      if (activeTab === 'ai') {
        const response = await axios.post(`${API_URL}/search`, {
          query: query,
          use_cag: useCag
        })
        setSearchResult(response.data)
        setFileResults(null)
      } else {
        const response = await axios.get(`${API_URL}/files/search`, {
          params: { query: query }
        })
        setFileResults(response.data)
        setSearchResult(null)
      }
    } catch (err) {
      console.error('Search Error:', err)
      setError('Failed to fetch results. Ensure backend is running.')
    } finally {
      setIsSearching(false)
    }
  }

  // Animation variants
  const containerVariants = {
    hidden: { opacity: 0, y: 20 },
    visible: { opacity: 1, y: 0, transition: { duration: 0.6, ease: "easeOut" } }
  }

  return (
    <div className="app-container">
      {/* LANDING SECTION */}
      <motion.div 
        className="hero-section"
        variants={containerVariants}
        initial="hidden"
        animate="visible"
      >
        <h1 className="main-title">AI - Powered Universal Search</h1>
        
        {/* TAB SWITCHER */}
        <div className="tabs-container glass-effect">
          <button 
            className={`tab-btn ${activeTab === 'ai' ? 'active' : ''}`}
            onClick={() => setActiveTab('ai')}
          >
            <Sparkles size={18} />
            AI Search
          </button>
          <button 
            className={`tab-btn ${activeTab === 'files' ? 'active' : ''}`}
            onClick={() => setActiveTab('files')}
          >
            <FileText size={18} />
            Universal Search
          </button>
        </div>

        <form className="search-box-container" onSubmit={handleSearch}>
          <div className="search-input-wrapper">
            <Search className="search-icon" size={24} color="#71717a" />
            <input 
              type="text" 
              className="search-input" 
              placeholder={activeTab === 'ai' ? "Ask a question about your docs..." : "Search files by name or content keywords..."}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {isSearching && <Loader2 className="animate-spin" size={20} color="#3b82f6" />}
          </div>
        </form>

        <div className="badges-row">
          <div className="badge glass-effect">
            <img src={notionIcon} alt="Notion" className="notion-icon-small" />
            <span>Notion Connected</span>
          </div>

          <div className="badge glass-effect">
            <img src={driveIcon} alt="Google Drive" className="notion-icon-small" />
            <span>Drive Connected</span>
          </div>

          {activeTab === 'ai' && (
            <button 
              className={`badge toggle-badge ${useCag ? 'cag-active' : ''} glass-effect`}
              onClick={() => setUseCag(!useCag)}
            >
              <span>CAG Search (Better)</span>
              {useCag ? <ToggleRight color="#3b82f6" size={28} /> : <ToggleLeft color="#71717a" size={28} />}
            </button>
          )}
        </div>
      </motion.div>

      {/* RESULTS SECTION - No AnimatePresence for stability */}
      <div className="results-wrapper">
        {/* AI SEARCH RESULTS */}
        {activeTab === 'ai' && searchResult && (
          <motion.div 
            className="results-container"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
          >
            <div className="result-card glass-effect">
              <div className="result-content markdown-body">
                <ReactMarkdown>{typeof searchResult.response === 'string' ? searchResult.response : ''}</ReactMarkdown>
              </div>

              {searchResult.sources && Array.isArray(searchResult.sources) && searchResult.sources.length > 0 && (
                <div className="sources-footer">
                  <div className="source-label">
                    <BookOpen size={16} />
                    <span>Source</span>
                  </div>
                  <div className="source-links">
                    {searchResult.sources.map((source, idx) => {
                      const isNotion = source?.type === 'notion';
                      const isDrive = source?.type === 'drive';
                      return (
                        <a key={idx} href={source?.url || '#'} target="_blank" rel="noreferrer" className="source-pill">
                          {isNotion ? <img src={notionIcon} className="source-icon-mini" alt="notion" /> : 
                           isDrive ? <img src={driveIcon} className="source-icon-mini" alt="drive" /> : 
                           <FileText size={14} />}
                          <span className="source-pill-text">{source?.title || 'Link'}</span>
                          <ExternalLink size={12} className="external-link-icon" />
                        </a>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          </motion.div>
        )}

        {/* FILE SEARCH RESULTS */}
        {activeTab === 'files' && fileResults && (
          <motion.div 
            className="results-container"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
          >
            <div className="file-results-header">
              Found {fileResults.total || 0} documents matching "{fileResults.query || query}"
            </div>
            
            <div className="file-grid">
              {Array.isArray(fileResults.results) && fileResults.results.length > 0 ? (
                fileResults.results.map((file, idx) => {
                  if (!file) return null;
                  return (
                    <div key={`${file.url}-${idx}`} className="file-card glass-effect">
                      <div className="file-card-top">
                        <div className="file-info">
                          {file.type === 'notion' ? (
                            <img src={notionIcon} className="file-type-icon" alt="notion" />
                          ) : file.type === 'drive' ? (
                            <img src={driveIcon} className="file-type-icon" alt="drive" />
                          ) : (
                            <FileText className="file-type-icon-generic" size={20} />
                          )}
                          <h3 className="file-title">{file.title || 'Untitled'}</h3>
                        </div>
                        <a href={file.url || '#'} target="_blank" rel="noreferrer" className="file-open-btn">
                          <ExternalLink size={16} />
                        </a>
                      </div>
                      
                      {file.snippet && (
                        <div className="file-snippet">
                          <Hash size={12} className="snippet-icon" />
                          <div className="snippet-text">
                            <ReactMarkdown>{typeof file.snippet === 'string' ? file.snippet : ''}</ReactMarkdown>
                          </div>
                        </div>
                      )}
                      
                      <div className="file-badge-row">
                        <span className={`match-badge ${file.match_type || 'unknown'}`}>
                          Matched by {file.match_type || 'unknown'}
                        </span>
                        <span className="type-badge">{file.type || 'local'}</span>
                      </div>
                    </div>
                  );
                })
              ) : (
                <div className="empty-state glass-effect">
                  No files matched your query. Try different keywords.
                </div>
              )}
            </div>
          </motion.div>
        )}
      </div>

      {error && <div className="error-toast">{error}</div>}
      
      <style>{`
        .hero-section {
          width: 100%;
          display: flex;
          flex-direction: column;
          align-items: center;
          gap: 32px;
          margin-bottom: 20px;
        }

        .main-title {
          font-size: 48px;
          color: #4F4D4D;
          text-align: center;
          margin-bottom: 8px;
        }

        .tabs-container {
          background: rgba(255, 255, 255, 0.8);
          padding: 6px;
          border-radius: 16px;
          display: flex;
          gap: 4px;
          box-shadow: 0 4px 20px rgba(0, 0, 0, 0.05);
        }

        .tab-btn {
          display: flex;
          align-items: center;
          gap: 8px;
          padding: 10px 24px;
          border-radius: 12px;
          border: none;
          background: transparent;
          font-weight: 600;
          color: #71717a;
          cursor: pointer;
          transition: all 0.2s ease;
        }

        .tab-btn:hover {
          color: #3b82f6;
          background: rgba(59, 130, 246, 0.05);
        }

        .tab-btn.active {
          background: #3b82f6;
          color: white;
          box-shadow: 0 4px 12px rgba(59, 130, 246, 0.3);
        }

        .search-box-container {
          width: 100%;
          max-width: 800px;
        }

        .search-input-wrapper {
          background: #FFFFFF;
          border-radius: 999px;
          padding: 18px 32px;
          display: flex;
          align-items: center;
          gap: 16px;
          box-shadow: 0 10px 40px rgba(0, 0, 0, 0.04);
          transition: all 0.3s ease;
          border: 1px solid rgba(0, 0, 0, 0.05);
        }

        .search-input-wrapper:focus-within {
          box-shadow: 0 10px 40px rgba(59, 130, 246, 0.1);
          border-color: rgba(59, 130, 246, 0.2);
        }

        .search-input {
          flex: 1;
          border: none;
          outline: none;
          font-size: 20px;
          color: #222222;
          background: transparent;
        }

        .badges-row {
          display: flex;
          gap: 16px;
          align-items: center;
        }

        .badge {
          display: flex;
          align-items: center;
          gap: 10px;
          padding: 10px 20px;
          border-radius: 999px;
          background: #FFFFFF;
          color: #333333;
          font-weight: 500;
          font-size: 15px;
          box-shadow: 0 4px 15px rgba(0, 0, 0, 0.03);
          border: 1px solid rgba(255, 255, 255, 0.4);
        }

        .toggle-badge {
          background: rgba(255, 255, 255, 0.8);
          padding-right: 12px;
          cursor: pointer;
        }

        .cag-active {
          border-color: #3b82f6;
          background: #eff6ff;
        }

        .results-wrapper {
          width: 100%;
          display: flex;
          justify-content: center;
        }

        .results-container {
          width: 100%;
          max-width: 900px;
          margin-top: 20px;
        }

        .result-card {
          width: 100%;
          background: #FFFFFF;
          border-radius: 32px;
          padding: 32px;
          box-shadow: 0 20px 60px rgba(0, 0, 0, 0.05);
          display: flex;
          flex-direction: column;
          gap: 24px;
        }

        .file-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
          gap: 20px;
          margin-top: 16px;
        }

        .file-card {
          background: white;
          border-radius: 20px;
          padding: 20px;
          display: flex;
          flex-direction: column;
          gap: 16px;
          box-shadow: 0 8px 24px rgba(0, 0, 0, 0.03);
          transition: transform 0.2s ease, box-shadow 0.2s ease;
        }

        .file-card:hover {
          transform: translateY(-4px);
          box-shadow: 0 12px 32px rgba(0, 0, 0, 0.06);
        }

        .file-card-top {
          display: flex;
          justify-content: space-between;
          align-items: flex-start;
        }

        .file-info {
          display: flex;
          align-items: center;
          gap: 12px;
          flex: 1;
        }

        .file-type-icon {
          width: 28px;
          height: 28px;
          object-fit: contain;
        }

        .file-type-icon-generic {
          color: #64748b;
        }

        .file-title {
          font-size: 16px;
          font-weight: 600;
          color: #1e293b;
          margin: 0;
          overflow: hidden;
          text-overflow: ellipsis;
          display: -webkit-box;
          -webkit-line-clamp: 2;
          -webkit-box-orient: vertical;
        }

        .file-open-btn {
          color: #94a3b8;
          padding: 4px;
          border-radius: 6px;
          transition: all 0.2s ease;
        }

        .file-open-btn:hover {
          color: #3b82f6;
          background: #eff6ff;
        }

        .file-snippet {
          font-size: 13px;
          color: #64748b;
          line-height: 1.5;
          display: flex;
          gap: 6px;
          background: #f8fafc;
          padding: 10px;
          border-radius: 10px;
          max-height: 120px;
          overflow: hidden;
        }

        .snippet-text {
          flex: 1;
        }

        .snippet-text p {
          margin: 0;
        }

        .snippet-text strong {
          color: #0f172a;
          background: #fef08a;
          padding: 0 2px;
          border-radius: 2px;
        }

        .file-badge-row {
          display: flex;
          justify-content: space-between;
          align-items: center;
          margin-top: auto;
        }

        .match-badge {
          font-size: 11px;
          font-weight: 700;
          text-transform: uppercase;
          padding: 4px 8px;
          border-radius: 6px;
        }

        .match-badge.title {
          background: #dcfce7;
          color: #166534;
        }

        .match-badge.content {
          background: #e0f2fe;
          color: #075985;
        }

        .type-badge {
          font-size: 11px;
          color: #94a3b8;
          font-weight: 500;
        }

        .file-results-header {
          font-size: 14px;
          color: #64748b;
          margin-bottom: 12px;
          padding-left: 4px;
        }

        .empty-state {
          grid-column: 1 / -1;
          padding: 60px;
          text-align: center;
          color: #94a3b8;
          font-size: 16px;
          border-radius: 24px;
        }

        .glass-effect {
          background: rgba(255, 255, 255, 0.8);
          backdrop-filter: blur(12px);
          -webkit-backdrop-filter: blur(12px);
          border: 1px solid rgba(255, 255, 255, 0.4);
        }

        .notion-icon-small {
          width: 24px;
          height: 24px;
          object-fit: contain;
        }

        .markdown-body {
          font-size: 18px;
          line-height: 1.6;
          color: #333333;
        }

        .markdown-body p {
          margin-bottom: 16px;
        }

        .markdown-body ul, .markdown-body ol {
          margin-bottom: 24px;
          padding-left: 28px;
          display: flex;
          flex-direction: column;
          gap: 12px;
        }

        .markdown-body li {
          line-height: 1.6;
        }

        .markdown-body li::marker {
          color: #3b82f6;
          font-weight: bold;
        }

        .error-toast {
          position: fixed;
          bottom: 40px;
          background: #ef4444;
          color: white;
          padding: 12px 24px;
          border-radius: 12px;
          box-shadow: 0 10px 30px rgba(239, 68, 68, 0.2);
          z-index: 100;
        }

        .animate-spin {
          animation: spin 1s linear infinite;
        }

        .sources-footer {
          margin-top: 24px;
          padding-top: 20px;
          border-top: 1px solid rgba(0, 0, 0, 0.05);
          display: flex;
          flex-direction: column;
          gap: 12px;
        }

        .source-label {
          display: flex;
          align-items: center;
          gap: 8px;
          font-size: 14px;
          font-weight: 600;
          color: #64748b;
          text-transform: uppercase;
          letter-spacing: 0.05em;
        }

        .source-links {
          display: flex;
          flex-wrap: wrap;
          gap: 10px;
        }

        .source-pill {
          display: flex;
          align-items: center;
          gap: 8px;
          padding: 8px 16px;
          background: #f1f5f9;
          border: 1px solid #e2e8f0;
          border-radius: 999px;
          color: #334155;
          font-size: 13px;
          font-weight: 500;
          text-decoration: none;
          transition: all 0.2s ease;
        }

        .source-pill:hover {
          background: #e2e8f0;
          border-color: #cbd5e1;
          transform: translateY(-1px);
          box-shadow: 0 4px 12px rgba(0, 0, 0, 0.05);
          color: #1e293b;
        }

        .source-pill svg {
          color: #94a3b8;
          flex-shrink: 0;
        }

        .source-icon-mini {
          width: 14px;
          height: 14px;
          object-fit: contain;
          flex-shrink: 0;
        }

        .source-pill-text {
          max-width: 250px;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }

        .external-link-icon {
          opacity: 0.5;
        }

        @keyframes spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }

        @media (max-width: 640px) {
          .main-title { font-size: 32px; }
          .hero-section { gap: 24px; }
          .badges-row { flex-direction: column; width: 100%; }
          .badge { width: 100%; justify-content: space-between; }
        }
      `}</style>
    </div>
  )
}

export default App
