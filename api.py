from fastapi import FastAPI, HTTPException, status, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
from collections import OrderedDict
import asyncio
import os
import threading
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

# The Vite dev server by default; set MINIC_CORS_ORIGINS (comma-separated) for other front ends.
CORS_ORIGINS = os.environ.get("MINIC_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=False,  # the API uses no cookies or auth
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
    trace_truncated: bool = False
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
# Maps session_id -> {"vm": VirtualMachine}, least recently used first.
# ponytail: in-process LRU capped at MAX_SESSIONS; use an external store if the API ever runs multi-process.
MAX_SESSIONS = int(os.environ.get("MINIC_MAX_SESSIONS", "50"))
DEBUG_SESSIONS: "OrderedDict[str, dict]" = OrderedDict()
SESSIONS_LOCK = threading.Lock()


def add_session(vm: VirtualMachine) -> str:
    session_id = str(uuid.uuid4())
    with SESSIONS_LOCK:
        DEBUG_SESSIONS[session_id] = {"vm": vm}
        while len(DEBUG_SESSIONS) > MAX_SESSIONS:
            DEBUG_SESSIONS.popitem(last=False)
    return session_id


def find_vm(session_id: str) -> Optional[VirtualMachine]:
    with SESSIONS_LOCK:
        session = DEBUG_SESSIONS.get(session_id)
        if session:
            DEBUG_SESSIONS.move_to_end(session_id)
        return session["vm"] if session else None


def get_vm(session_id: str) -> VirtualMachine:
    vm = find_vm(session_id)
    if vm is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    return vm


def vm_state(vm: VirtualMachine, status: Optional[str] = None) -> dict:
    halted = vm.ip >= len(vm.instructions) or vm.error is not None  # a faulted program cannot go on
    return {
        "status": status or ("ERROR" if vm.error else "HALTED" if halted else "STEP"),
        "ip": vm.ip,
        "stack": vm.stack,
        "memory": vm.current_memory,
        "physical_memory": {str(k): v for k, v in vm.memory.items()},
        "stdout": vm.stdout,
        "is_halted": halted,
        "error": str(vm.error) if vm.error else None,
    }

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
        vm.execute()  # bounded by vm.max_steps
        
        return RunResult(
            success=True,
            final_stack=vm.stack,
            final_memory=vm.current_memory,
            physical_memory={str(k): v for k, v in vm.memory.items()},
            trace=vm.trace_logs,
            trace_truncated=len(vm.trace_logs) < vm.steps,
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
        session_id = add_session(VirtualMachine(instructions, trace_limit=0))
        
        ir_dicts = [{"ip": i, "opcode": inst.opcode, "operand": inst.operand, "line": inst.line} 
                    for i, inst in enumerate(instructions)]
                    
        return {"session_id": session_id, "ir_instructions": ir_dicts}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/debug/break")
def debug_set_breakpoint(payload: DebugActionPayload):
    vm = get_vm(payload.session_id)
    if payload.breakpoint_ip is not None:
        vm.breakpoints.add(payload.breakpoint_ip)
    return {"breakpoints": list(vm.breakpoints)}

@app.post("/debug/breakpoints/sync")
def sync_breakpoints(payload: BreakpointSyncPayload):
    vm = get_vm(payload.session_id)
    vm.breakpoints = set(payload.breakpoint_ips)
    return {"success": True, "breakpoints": list(vm.breakpoints)}

@app.post("/debug/step")
def debug_step(payload: DebugActionPayload):
    vm = get_vm(payload.session_id)
    try:
        vm.step()  # no-op once halted
        return vm_state(vm)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/debug/continue")
def debug_continue(payload: DebugActionPayload):
    vm = get_vm(payload.session_id)
    try:
        return vm_state(vm, vm.continue_execution())
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/debug/state/{session_id}")
def debug_state(session_id: str):
    return vm_state(get_vm(session_id))

@app.websocket("/debug/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await websocket.accept()
    vm = find_vm(session_id)
    if vm is None:
        await websocket.close(code=1008)
        return

    await websocket.send_json(vm_state(vm, "CONNECTED"))
    
    try:
        while True:
            data = await websocket.receive_text()
            payload = json.loads(data)
            action = payload.get("action")
            
            if action == "step":
                try:
                    vm.step()  # no-op once halted; the reply says HALTED
                    await websocket.send_json(vm_state(vm))
                except Exception as e:
                    await websocket.send_json({"status": "ERROR", "error": str(e)})
                        
            elif action == "continue":
                try:
                    # Off the event loop: a long run must not freeze every other client.
                    status_flag = await asyncio.to_thread(vm.continue_execution)
                    await websocket.send_json(vm_state(vm, status_flag))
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
