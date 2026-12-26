from fastapi import FastAPI, HTTPException, status, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import uuid
import json

# Compiler Ecosystem Imports
from lexer import Lexer, Token
from mini_parser import Parser
from optimizer import ConstantFolder
from semantic import SemanticAnalyzer
from ir_generator import IRGenerator, Instruction
from virtual_machine import VirtualMachine
from exceptions import CompilerError
from fastapi.middleware.cors import CORSMiddleware
from heuristic_analyzer import HeuristicAnalyzer

app = FastAPI(title="Mini C API", description="Native Compilation and Debugging Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==========================================
# Schema Definitions
# ==========================================

class CodePayload(BaseModel):
    source_code: str

class DebugActionPayload(BaseModel):
    session_id: str
    breakpoint_ip: Optional[int] = None

class BreakpointSyncPayload(BaseModel):
    session_id: str
    breakpoint_ips: List[int]

class CompileResult(BaseModel):
    success: bool
    tokens: List[Dict[str, Any]]
    ast_tree: List[str]
    ir_instructions: List[Dict[str, Any]]
    error: Optional[str] = None

class RunResult(BaseModel):
    success: bool
    final_stack: List[int]
    final_memory: Dict[str, int]
    physical_memory: Optional[Dict[str, int]] = None
    trace: List[Dict[str, Any]]
    stdout: List[str]
    error: Optional[str] = None

class DebugState(BaseModel):
    ip: int
    stack: List[int]
    memory: Dict[str, int]
    physical_memory: Optional[Dict[str, int]] = None
    stdout: List[str]
    is_halted: bool

# ==========================================
# Global Memory Session Store
# ==========================================
# Maps session_id -> {"vm": VirtualMachine}
DEBUG_SESSIONS = {}

# ==========================================
# Pipeline Utility
# ==========================================

def execute_pipeline(source: str):
    """Executes code seamlessly across the entire native pipeline."""
    lexer = Lexer(source)
    tokens = lexer.tokenize()
    
    parser = Parser(tokens)
    ast = parser.parse_program()
    
    optimizer = ConstantFolder()
    optim_ast = optimizer.optimize(ast)
    
    analyzer = SemanticAnalyzer()
    analyzer.analyze(optim_ast)
    
    generator = IRGenerator()
    instructions = generator.generate(optim_ast)
    
    return tokens, optim_ast, instructions


# ==========================================
# Endpoints
# ==========================================

@app.post("/compile", response_model=CompileResult)
def compile_code(payload: CodePayload):
    try:
        tokens, ast, instructions = execute_pipeline(payload.source_code)
        
        # Serialize Native Data
        tok_dicts = [{"type": t.type.name, "value": t.value, "line": t.line} for t in tokens]
        ast_lines = ast.get_tree_lines()
        ir_dicts = [{"opcode": i.opcode, "operand": i.operand, "line": i.line} for i in instructions]
        
        return CompileResult(
            success=True,
            tokens=tok_dicts,
            ast_tree=ast_lines,
            ir_instructions=ir_dicts
        )
    except Exception as e:
        return CompileResult(
            success=False,
            tokens=[],
            ast_tree=[],
            ir_instructions=[],
            error=str(e)
        )

@app.post("/run", response_model=RunResult)
def run_code(payload: CodePayload):
    try:
        _, _, instructions = execute_pipeline(payload.source_code)
        
        vm = VirtualMachine(instructions)
        vm.execute()
        
        return RunResult(
            success=True,
            final_stack=vm.stack,
            final_memory=vm.current_memory,
            physical_memory={str(k): v for k, v in vm.memory.items()},
            trace=vm.trace_logs,
            stdout=vm.stdout
        )
    except Exception as e:
        return RunResult(
            success=False,
            final_stack=[],
            final_memory={},
            trace=[],
            stdout=[],
            error=str(e)
        )

@app.post("/debug/start")
def debug_start(payload: CodePayload):
    try:
        _, _, instructions = execute_pipeline(payload.source_code)
        session_id = str(uuid.uuid4())
        
        vm = VirtualMachine(instructions)
        DEBUG_SESSIONS[session_id] = {
            "vm": vm
        }
        
        ir_dicts = [{"ip": i, "opcode": inst.opcode, "operand": inst.operand, "line": inst.line} 
                    for i, inst in enumerate(instructions)]
                    
        return {"session_id": session_id, "ir_instructions": ir_dicts}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/debug/break")
def debug_set_breakpoint(payload: DebugActionPayload):
    session = DEBUG_SESSIONS.get(payload.session_id)
    if not session: raise HTTPException(status_code=404, detail="Session not found.")
    
    vm = session["vm"]
    if payload.breakpoint_ip is not None:
        vm.breakpoints.add(payload.breakpoint_ip)
    return {"breakpoints": list(vm.breakpoints)}

@app.post("/debug/breakpoints/sync")
def sync_breakpoints(payload: BreakpointSyncPayload):
    session = DEBUG_SESSIONS.get(payload.session_id)
    if not session: raise HTTPException(status_code=404, detail="Session not found.")
    
    vm = session["vm"]
    vm.breakpoints = set(payload.breakpoint_ips)
    return {"success": True, "breakpoints": list(vm.breakpoints)}

@app.post("/debug/step")
def debug_step(payload: DebugActionPayload):
    session = DEBUG_SESSIONS.get(payload.session_id)
    if not session: raise HTTPException(status_code=404, detail="Session not found.")
    
    vm = session["vm"]
    
    try:
        if vm.ip >= len(vm.instructions):
            return {"status": "HALTED"}
            
        vm.step()
        return {"ip": vm.ip, "stack": vm.stack, "memory": vm.current_memory, "stdout": vm.stdout}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/debug/continue")
def debug_continue(payload: DebugActionPayload):
    session = DEBUG_SESSIONS.get(payload.session_id)
    if not session: raise HTTPException(status_code=404, detail="Session not found.")
    
    vm = session["vm"]
    try:
        status_flag = vm.continue_execution()
        return {
            "status": status_flag, 
            "ip": vm.ip, 
            "stack": vm.stack, 
            "memory": vm.current_memory,
            "physical_memory": {str(k): v for k, v in vm.memory.items()},
            "stdout": vm.stdout
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/debug/state/{session_id}")
def debug_state(session_id: str):
    session = DEBUG_SESSIONS.get(session_id)
    if not session: raise HTTPException(status_code=404, detail="Session not found.")
    
    vm = session["vm"]
    return {
        "ip": vm.ip,
        "stack": vm.stack,
        "memory": getattr(vm, "current_memory", getattr(vm, "global_memory", {})),
        "stdout": vm.stdout,
        "is_halted": vm.ip >= len(vm.instructions)
    }

@app.websocket("/debug/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await websocket.accept()
    session = DEBUG_SESSIONS.get(session_id)
    if not session:
        await websocket.close(code=1008)
        return
        
    vm = session["vm"]
    
    # Send initial state
    await websocket.send_json({
        "status": "CONNECTED",
        "ip": vm.ip,
        "stack": vm.stack,
        "memory": getattr(vm, "current_memory", getattr(vm, "global_memory", {})),
        "stdout": vm.stdout
    })
    
    try:
        while True:
            data = await websocket.receive_text()
            payload = json.loads(data)
            action = payload.get("action")
            
            if action == "step":
                if vm.ip >= len(vm.instructions):
                    await websocket.send_json({"status": "HALTED"})
                else:
                    try:
                        vm.step()
                        await websocket.send_json({
                            "status": "STEP",
                            "ip": vm.ip,
                            "stack": vm.stack,
                            "memory": vm.current_memory,
            "physical_memory": {str(k): v for k, v in vm.memory.items()},
                            "stdout": vm.stdout
                        })
                    except Exception as e:
                        await websocket.send_json({"status": "ERROR", "error": str(e)})
                        
            elif action == "continue":
                try:
                    status_flag = vm.continue_execution()
                    await websocket.send_json({
                        "status": status_flag,
                        "ip": vm.ip,
                        "stack": vm.stack,
                        "memory": vm.current_memory,
            "physical_memory": {str(k): v for k, v in vm.memory.items()},
                        "stdout": vm.stdout
                    })
                except Exception as e:
                    await websocket.send_json({"status": "ERROR", "error": str(e)})
                    
            elif action == "sync_breakpoints":
                ips = payload.get("ips", [])
                vm.breakpoints = set(ips)
                await websocket.send_json({"status": "SYNCED", "breakpoints": list(vm.breakpoints)})
                
    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"WebSocket error: {e}")
        await websocket.close()

@app.post("/debug/check")
def debug_check(payload: CodePayload):
    """Rule-based checks (heuristic_analyzer.py): unchanging loop conditions, division by zero."""
    analyzer = HeuristicAnalyzer(payload.source_code)
    explanation, fixed_code = analyzer.analyze()
    return {
        "explanation": explanation,
        "fixed_code": fixed_code
    }
