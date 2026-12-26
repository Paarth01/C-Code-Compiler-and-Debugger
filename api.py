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
from fastapi.responses import JSONResponse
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
    final_stack: List[Any]  # a fault can leave a printf format string on the stack
    final_memory: Dict[str, Any]
    physical_memory: Optional[Dict[str, Any]] = None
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
# Maps session_id -> {"vm": VirtualMachine, "lock": threading.Lock}, least recently used first.
# ponytail: in-process LRU capped at MAX_SESSIONS; use an external store if the API ever runs multi-process.
MAX_SESSIONS = int(os.environ.get("MINIC_MAX_SESSIONS", "50"))
DEBUG_SESSIONS: "OrderedDict[str, dict]" = OrderedDict()
SESSIONS_LOCK = threading.Lock()


def add_session(vm: VirtualMachine) -> str:
    session_id = str(uuid.uuid4())
    with SESSIONS_LOCK:
        DEBUG_SESSIONS[session_id] = {"vm": vm, "lock": threading.Lock()}
        while len(DEBUG_SESSIONS) > MAX_SESSIONS:
            DEBUG_SESSIONS.popitem(last=False)
    return session_id


def find_session(session_id: str) -> Optional[dict]:
    with SESSIONS_LOCK:
        session = DEBUG_SESSIONS.get(session_id)
        if session:
            DEBUG_SESSIONS.move_to_end(session_id)
        return session


def with_vm(session_id: str, action):
    """Run action(vm) holding the session's lock, so two requests never use one VM at once.
    Never waits: 404 for an unknown session, 409 while another request is using it."""
    session = find_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    if not session["lock"].acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Session is busy")
    try:
        return action(session["vm"])
    finally:
        session["lock"].release()


def vm_state(vm: VirtualMachine, status: Optional[str] = None) -> dict:
    halted = vm.ip >= len(vm.instructions) or vm.error is not None  # a faulted program cannot go on
    return {
        "status": status or ("ERROR" if vm.error else "HALTED" if halted else "STEP"),
        "ip": vm.ip,
        "stack": list(vm.stack),  # copies: the reply is sent after the session lock is released
        "memory": vm.current_memory,
        "physical_memory": {str(k): v for k, v in vm.memory.items()},
        "stdout": list(vm.stdout),
        "is_halted": halted,
        "error": str(vm.error) if vm.error else None,
    }


def advance(vm: VirtualMachine, action: str) -> dict:
    """Step or continue. A runtime error becomes an ERROR state that keeps the output so far."""
    try:
        if action == "step":
            vm.step()  # no-op once halted
            return vm_state(vm)
        return vm_state(vm, vm.continue_execution())
    except Exception as e:
        return {**vm_state(vm), "status": "ERROR", "error": str(e)}


def rest_advance(session_id: str, action: str):
    state = with_vm(session_id, lambda vm: advance(vm, action))
    if state["status"] == "ERROR":
        return JSONResponse(status_code=400, content={"detail": state["error"], **state})
    return state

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

def run_result(vm: Optional[VirtualMachine], error: Optional[str] = None) -> RunResult:
    if vm is None:  # the program did not compile
        return RunResult(success=False, final_stack=[], final_memory={}, trace=[], stdout=[], error=error)
    # After a runtime error this is still what the program did up to it, output included.
    return RunResult(
        success=error is None,
        final_stack=vm.stack,
        final_memory=vm.current_memory,
        physical_memory={str(k): v for k, v in vm.memory.items()},
        trace=vm.trace_logs,
        trace_truncated=len(vm.trace_logs) < vm.steps,
        stdout=vm.stdout,
        error=error,
    )

@app.post("/run", response_model=RunResult)
def run_code(payload: CodePayload):
    vm = None
    try:
        _, _, instructions = execute_pipeline(payload.source_code)

        vm = VirtualMachine(instructions)
        vm.execute()  # bounded by vm.max_steps

        return run_result(vm)  # built inside the try, so a bad value is an error result, not a 500
    except Exception as e:
        return run_result(vm, str(e))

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
    def add(vm):
        if payload.breakpoint_ip is not None:
            vm.breakpoints.add(payload.breakpoint_ip)
        return {"breakpoints": list(vm.breakpoints)}
    return with_vm(payload.session_id, add)

@app.post("/debug/breakpoints/sync")
def sync_breakpoints(payload: BreakpointSyncPayload):
    def sync(vm):
        vm.breakpoints = set(payload.breakpoint_ips)
        return {"success": True, "breakpoints": list(vm.breakpoints)}
    return with_vm(payload.session_id, sync)

@app.post("/debug/step")
def debug_step(payload: DebugActionPayload):
    return rest_advance(payload.session_id, "step")

@app.post("/debug/continue")
def debug_continue(payload: DebugActionPayload):
    return rest_advance(payload.session_id, "continue")

@app.get("/debug/state/{session_id}")
def debug_state(session_id: str):
    return with_vm(session_id, vm_state)

@app.websocket("/debug/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await websocket.accept()
    if find_session(session_id) is None:
        await websocket.close(code=1008)
        return

    def reply(action) -> dict:
        """with_vm for this socket: an unknown or busy session becomes an ERROR reply.
        session_lost tells a session that is gone (evicted) from one that is only busy."""
        try:
            return with_vm(session_id, action)
        except HTTPException as e:
            return {"status": "ERROR", "error": e.detail, "session_lost": e.status_code == 404}

    await websocket.send_json(reply(lambda vm: vm_state(vm, "CONNECTED")))

    try:
        while True:
            data = await websocket.receive_text()
            payload = json.loads(data)
            action = payload.get("action")

            if action == "step":
                await websocket.send_json(reply(lambda vm: advance(vm, "step")))  # HALTED once finished

            elif action == "continue":
                # Off the event loop: a long run must not freeze every other client. The worker
                # thread takes the session lock itself.
                await websocket.send_json(await asyncio.to_thread(reply, lambda vm: advance(vm, "continue")))

            elif action == "sync_breakpoints":
                ips = set(payload.get("ips", []))
                def sync(vm):
                    vm.breakpoints = ips
                    return {"status": "SYNCED", "breakpoints": list(ips)}
                await websocket.send_json(reply(sync))
                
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
