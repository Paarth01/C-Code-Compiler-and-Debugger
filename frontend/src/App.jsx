import React, { useState, useRef, useEffect } from 'react';
import Editor from '@monaco-editor/react';
import { Play, Bug, StepForward, FastForward, Square, Terminal, Trash2, Cpu, Wand2 } from 'lucide-react';

const API_BASE = import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000";

const DEFAULT_CODE = `int limit = 5 + 3;
int count = 0;

while (count < limit) {
    count = count + 1;
}
`;

function App() {
  const [code, setCode] = useState(DEFAULT_CODE);
  const [fixedCode, setFixedCode] = useState(null);
  const [sessionId, setSessionId] = useState(null);
  
  // Execution Context
  const [memory, setMemory] = useState({});
  const [stack, setStack] = useState([]);
  const [logs, setLogs] = useState([]);
  const [stdout, setStdout] = useState([]);
  
  // Debug Mapping
  const [irMap, setIrMap] = useState([]); 
  const [breakpoints, setBreakpoints] = useState(new Set());
  const [currentLine, setCurrentLine] = useState(null);
  
  // Monaco refs
  const editorRef = useRef(null);
  const monacoRef = useRef(null);
  const decorationsRef = useRef([]);
  const wsRef = useRef(null);

  const addLog = (msg, type='info') => {
    setLogs(prev => [...prev, { text: msg, type }]);
  };

  const clearLogs = () => setLogs([]);

  const handleCompile = async () => {
    clearLogs();
    try {
      addLog("Compiling code natively...", 'info');
      const res = await fetch(`${API_BASE}/compile`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_code: code })
      });
      const data = await res.json();
      
      if (!data.success) {
        addLog(`Compile Error: ${data.error}`, 'error');
        return;
      }
      
      addLog(`Compilation successful. Generated ${data.ir_instructions.length} IR instructions.`, 'success');
    } catch (err) {
      addLog(`Network failed: ${err.message}`, 'error');
    }
  };

  const handleAutoDebug = async () => {
    clearLogs();
    try {
      addLog("Running rule-based checks...", 'info');
      const res = await fetch(`${API_BASE}/debug/check`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_code: code })
      });
      const data = await res.json();
      
      addLog(`[Checks]: ${data.explanation}`, 'warning');
      setFixedCode(data.fixed_code);
      
    } catch (err) {
      addLog(`Network failed: ${err.message}`, 'error');
    }
  };

  const handleRun = async () => {
    clearLogs();
    try {
      addLog("Running program...", 'info');
      const res = await fetch(`${API_BASE}/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_code: code })
      });
      const data = await res.json();
      
      if (!data.success) {
        addLog(`Execution Error: ${data.error}`, 'error');
        // Still show what the program printed (and its state) up to the error.
        setMemory(data.final_memory || {});
        setStack(data.final_stack || []);
        setStdout(data.stdout || []);
        return;
      }

      setMemory(data.final_memory);
      setStack(data.final_stack);
      setStdout(data.stdout || []);
      addLog(`Execution complete! Trace logged.`, 'success');
      
    } catch (err) {
      addLog(`Network failed: ${err.message}`, 'error');
    }
  };

  const startDebug = async () => {
    clearLogs();
    try {
      addLog("Bootstrapping bounded debug session on backend...", 'info');
      const res = await fetch(`${API_BASE}/debug/start`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_code: code })
      });
      
      if (!res.ok) {
        const errorData = await res.json();
        addLog(`Debug Start Failed: ${errorData.detail}`, 'error');
        return;
      }
      
      const data = await res.json();
      setSessionId(data.session_id);
      setIrMap(data.ir_instructions);
      setMemory({});
      setStack([]);
      setStdout([]);
      
      const firstLine = data.ir_instructions.length > 0 ? data.ir_instructions[0].line : null;
      setCurrentLine(firstLine);
      
      addLog(`Debug session active [ID: ${data.session_id.slice(0,8)}]`, 'success');
      
      // Initialize WebSocket
      const wsUrl = API_BASE.replace("http://", "ws://").replace("https://", "wss://");
      const ws = new WebSocket(`${wsUrl}/debug/ws/${data.session_id}`);
      wsRef.current = ws;
      
      ws.onopen = () => {
        addLog("WebSocket Debug Link Established.", 'success');
        
        const activeIps = [];
        for (const bpLine of breakpoints) {
          const matchingIP = data.ir_instructions.find(ir => ir.line === bpLine);
          if (matchingIP) activeIps.push(matchingIP.ip);
        }
        if (activeIps.length > 0) {
            ws.send(JSON.stringify({ action: "sync_breakpoints", ips: activeIps }));
        }
      };
      
      ws.onmessage = (event) => {
          const msg = JSON.parse(event.data);
          if (msg.status === "ERROR") {
              addLog(`Debugger Action Error: ${msg.error}`, 'error');
              if (msg.is_halted) {
                  // A runtime fault ends the program: show its output and state, then end the session.
                  // (A "Session is busy" reply has no state and leaves the session open.)
                  setMemory(msg.memory || {});
                  setStack(msg.stack || []);
                  setStdout(msg.stdout || []);
                  handleStop();
              } else if (msg.session_lost) {
                  // The server dropped the session (e.g. evicted): leave debug mode, keep what is shown.
                  handleStop();
              }
              return;
          }
          
          if (msg.status === "HALTED") {
              // Show the final state (and the program's output) before closing the session.
              setMemory(msg.memory || {});
              setStack(msg.stack || []);
              setStdout(msg.stdout || []);
              handleStop();
              addLog("Execution Reached EOF smoothly.", 'success');
              return;
          }
          
          if (msg.status === "CONNECTED" || msg.status === "STEP" || msg.status === "BREAKPOINT") {
              if (msg.status === "BREAKPOINT") {
                  addLog("Halted eagerly at Breakpoint.", 'warning');
              }
              setMemory(msg.memory || {});
              setStack(msg.stack || []);
              setStdout(msg.stdout || []);
              
              const inst = data.ir_instructions.find(i => i.ip === msg.ip);
              setCurrentLine(inst ? inst.line : null);
          }
      };

      ws.onclose = () => {
          addLog("WebSocket Stream Disconnected.", 'info');
      };

    } catch (err) {
      addLog(`Network failed: ${err.message}`, 'error');
    }
  };

  const handleStep = () => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
    wsRef.current.send(JSON.stringify({ action: "step" }));
  };

  const handleContinue = () => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
    addLog("Continuing execution to next break...", 'info');
    wsRef.current.send(JSON.stringify({ action: "continue" }));
  };

  const handleStop = () => {
    if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
    }
    setSessionId(null);
    setCurrentLine(null);
    addLog("Debug session terminated manually/automatically.", 'info');
  };

  // --- Monaco Editor Enhancements ---
  const handleEditorMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;
    
    editor.onMouseDown((e) => {
      if (e.target.type === monaco.editor.MouseTargetType.GUTTER_LINE_NUMBERS) {
        const lineNumber = e.target.position.lineNumber;
        setBreakpoints(prev => {
          const next = new Set(prev);
          if (next.has(lineNumber)) next.delete(lineNumber);
          else next.add(lineNumber);
          return next;
        });
      }
    });
  };

  useEffect(() => {
    if (!editorRef.current || !monacoRef.current) return;
    const monaco = monacoRef.current;
    
    // Dynamic Breakpoint Sync natively over WebSockets
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      const activeIps = [];
      for (const bpLine of breakpoints) {
        const match = irMap.find(ir => ir.line === bpLine);
        if (match) activeIps.push(match.ip);
      }
      wsRef.current.send(JSON.stringify({ action: "sync_breakpoints", ips: activeIps }));
    }

    
    let newDecos = [];
    
    for (const bp of breakpoints) {
      newDecos.push({
        range: new monaco.Range(bp, 1, bp, 1),
        options: {
          isWholeLine: false,
          glyphMarginClassName: 'breakpoint-glyph'
        }
      });
    }
    
    if (currentLine) {
      newDecos.push({
        range: new monaco.Range(currentLine, 1, currentLine, 1),
        options: {
          isWholeLine: true,
          className: 'active-execution-line'
        }
      });
    }

    decorationsRef.current = editorRef.current.deltaDecorations(decorationsRef.current, newDecos);
  }, [breakpoints, currentLine]);

  return (
    <div className="app-container">
      {/* Navbar Controls */}
      <div className="glass-panel toolbar">
        <div className="brand">
          <div className="brand-dot"></div>
          Mini C IDE
        </div>
        <div className="controls">
          <button className="btn-secondary" onClick={handleCompile} disabled={sessionId !== null}>
              <Cpu size={16} /> Compile
          </button>
          <button className="btn-primary" onClick={handleRun} disabled={sessionId !== null}>
            <Play size={16} /> Run
          </button>
          {!sessionId ? (
            <>
              <button className="btn-success" onClick={startDebug}>
                <Bug size={16} /> Debug
              </button>
              <button className="btn-secondary" style={{borderColor: '#8b5cf6', color: '#8b5cf6'}} onClick={handleAutoDebug}>
                <Wand2 size={16} /> Check Code
              </button>
            </>
          ) : (
            <>
              <button className="btn-secondary" onClick={handleStep}>
                <StepForward size={16} /> Step
              </button>
              <button className="btn-secondary" onClick={handleContinue}>
                <FastForward size={16} /> Continue
              </button>
              <button className="btn-secondary" style={{borderColor: '#ef4444', color: '#ef4444'}} onClick={handleStop}>
                <Square size={16} /> Stop
              </button>
            </>
          )}
        </div>
      </div>

      <div className="workspace">
        {/* Monaco Editor Canvas */}
        <div className="glass-panel editor-section">
          <div className="panel-header">
            <span>Editor (main.c)</span>
            <span style={{color: 'var(--accent)'}}>{sessionId ? "DEBUG MODE (Locked)" : "EDIT MODE"}</span>
          </div>
          <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
            <div className="editor-wrapper" style={{ flex: 1, minWidth: 0 }}>
              <Editor
                height="100%"
                theme="vs-dark"
                language="c"
                value={code}
                onChange={v => setCode(v)}
                onMount={handleEditorMount}
                options={{
                  glyphMargin: true,
                  minimap: { enabled: false },
                  lineNumbersMinChars: 3,
                  readOnly: sessionId !== null, 
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 14,
                  smoothScrolling: true,
                  cursorBlinking: "smooth"
                }}
              />
            </div>
            {fixedCode && fixedCode !== code && (
              <div style={{ flex: 1, minWidth: 0, borderLeft: '1px solid var(--glass-border)', display: 'flex', flexDirection: 'column' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 16px', background: 'rgba(0,0,0,0.2)', borderBottom: '1px solid var(--glass-border)' }}>
                  <span style={{color: 'var(--success)', fontSize: '0.9rem', fontWeight: 600, display: 'flex', alignItems: 'center', gap: '6px'}}>
                    <Wand2 size={16} /> Suggested Fix
                  </span>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <button className="btn-success" style={{padding: '6px 12px', fontSize: '0.8rem'}} onClick={() => { setCode(fixedCode); setFixedCode(null); addLog("Applied suggested fix", "success"); }}>Apply Fix</button>
                    <button className="btn-secondary" style={{padding: '6px 12px', fontSize: '0.8rem'}} onClick={() => setFixedCode(null)}>Dismiss</button>
                  </div>
                </div>
                <div className="editor-wrapper" style={{ flex: 1, minWidth: 0 }}>
                  <Editor
                    height="100%"
                    theme="vs-dark"
                    language="c"
                    value={fixedCode}
                    options={{
                      minimap: { enabled: false },
                      readOnly: true,
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 14,
                      lineNumbersMinChars: 3,
                    }}
                  />
                </div>
              </div>
            )}
          </div>
          {/* Stdout Terminal Bottom Pane */}
          <div className="glass-panel" style={{ marginTop: '16px', minHeight: '150px', display: 'flex', flexDirection: 'column' }}>
            <div className="panel-header" style={{ padding: '8px 16px', background: 'rgba(0,0,0,0.3)', borderBottom: '1px solid var(--glass-border)' }}>
              <span style={{ color: 'var(--success)', fontWeight: 600 }}>Standard Output</span>
            </div>
            <div style={{ padding: '12px', background: '#09090b', flex: 1, overflowY: 'auto', fontFamily: "'JetBrains Mono', monospace", color: '#e4e4e7', fontSize: '14px' }}>
              {stdout.length === 0 ? (
                 <div style={{ opacity: 0.5, fontStyle: 'italic' }}>Program output will appear here...</div>
              ) : (
                 // One entry per printf call; join them so output reads as it would in a terminal.
                 <div style={{ whiteSpace: 'pre-wrap' }}>{stdout.join("")}</div>
              )}
            </div>
          </div>
        </div>

        {/* Analytics & State Bounds */}
        <div className="side-panels">
          <div className="glass-panel state-panel">
            <div className="panel-header">Variable Memory Pool</div>
            <div className="data-list">
              {Object.keys(memory).length === 0 ? (
                <div className="empty-state">No local variables detected.</div>
              ) : (
                Object.entries(memory).map(([key, val]) => (
                  <div key={key} className="data-row">
                    <span className="val-key">{key}</span>
                    <span className="val-value">{val}</span>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="glass-panel state-panel">
            <div className="panel-header">Operand Stack</div>
            <div className="data-list">
               {stack.length === 0 ? (
                <div className="empty-state">Operand stack is empty.</div>
              ) : (
                stack.map((val, idx) => (
                  <div key={idx} className="data-row">
                    <span className="val-key">[{idx}]</span>
                    <span className="val-value">{val}</span>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="glass-panel console-panel">
            <div className="panel-header" style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center'}}>
               <div style={{display: 'flex', alignItems: 'center'}}>
                 <Terminal size={14} style={{marginRight: '6px'}}/> Logs & Output
               </div>
               <button onClick={clearLogs} style={{background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', opacity: 0.7}}>
                 <Trash2 size={14} />
               </button>
            </div>
            <div className="console-output">
              {logs.map((log, idx) => (
                <div key={idx} className={`console-${log.type}`}>
                  {'>'} {log.text}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default App;
