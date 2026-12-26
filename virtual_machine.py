from typing import List, Optional
from ir_generator import Instruction
from exceptions import VMError

def wrap32(v: int) -> int:
    """Reduce to a signed 32-bit int, as gcc does for int. Also keeps every value (and step) small."""
    return ((v + 2**31) & 0xFFFFFFFF) - 2**31


def c_div(left: int, right: int) -> int:
    """Integer division truncating toward zero, as in C (Python's // rounds toward -inf)."""
    q = abs(left) // abs(right)
    return wrap32(q if (left < 0) == (right < 0) else -q)


ESCAPES = {'n': '\n', 't': '\t', '\\': '\\', '"': '"'}


def c_format(fmt: str, values) -> str:
    """printf's subset: %d, %%, and the escapes \\n \\t \\\\ \\" (the lexer keeps them raw).
    A %d with no value left is printed as written."""
    out, values, i = [], list(values), 0
    while i < len(fmt):
        pair = fmt[i:i + 2]
        if pair[:1] == '\\' and pair[1:] in ESCAPES:
            out.append(ESCAPES[pair[1:]])
        elif pair == '%%':
            out.append('%')
        elif pair == '%d' and values:
            out.append(str(values.pop(0)))
        else:
            out.append(fmt[i])
            i += 1
            continue
        i += 2
    return ''.join(out)


STACK_BASE = 1000        # variables and frames get cells from here up...
HEAP_BASE = 100_000_000  # ...and never reach malloc's cells, which start here (memory is sparse, so room is free)
MAX_CALL_DEPTH = 100_000  # a frame costs Python memory even with no locals, so runaway recursion must end


class CallFrame:
    """Represents an isolated functional scope instantiation frame."""
    def __init__(self, return_ip: int, stack_addr: int):
        self.return_ip = return_ip
        self.stack_addr = stack_addr  # next free cell at the call; RET frees the callee's cells
        self.env = {} # Local variables mapping name -> virtual address
        self.sizes = {}  # name -> cells ALLOC_VAR gave it, so the same declaration can reuse them

class VirtualMachine:
    """Turing-Complete Execution Framework with Branching and Functional Matrixing."""
    def __init__(self, instructions: List[Instruction], max_steps: Optional[int] = 1_000_000, trace_limit: int = 10_000):
        self.instructions = instructions
        self.max_steps = max_steps      # bounds the run, so an infinite loop ends in a VMError; None = no limit
        self.trace_limit = trace_limit  # trace entries kept (stack + top-frame variables); 0 = no trace
        self.steps = 0
        self.ip = 0                 
        self.stack = []             
        
        self.global_env = {}
        self.global_sizes = {}  # as CallFrame.sizes, for top-level declarations
        self.call_stack: List[CallFrame] = []
        
        self.memory = {}
        self.next_stack_addr = STACK_BASE
        self.heap_addr = HEAP_BASE
        
        self.trace_logs = []        
        self.breakpoints = set()
        self.hit_breakpoint = False  # continue_execution has stopped at a breakpoint
        self.pause_requested = False  # set (e.g. by a Ctrl-C handler) to stop continue_execution between instructions
        self.stdout = []
        self.error = None  # the first runtime error; the program is dead after it


    @property
    def current_env(self):
        if self.call_stack: return self.call_stack[-1].env
        return self.global_env

    @property
    def current_memory(self):
        """Active local environment resolved variables accurately."""
        return {k: self.memory.get(v, 0) for k, v in self.current_env.items()}

    def print_trace(self):
        print("\n" + "=" * 100)
        print("                           VIRTUAL MACHINE RUNTIME TRACE")
        print("=" * 100)
        print(f"{'IP':<4} | {'OPCODE':<15} | {'OPERAND':<10} | {'STACK STATE':<20} | {'BINDINGS (TOP FRAME)'}")
        print("-" * 100)
        for log in self.trace_logs:
            print(f"{log['ip']:03d}  | {log['opcode']:<15} | {str(log['operand']):<10} | {str(log['stack']):<20} | {log['memory']}")
        
        print("-" * 100)
        print(f"[FINAL SYSTEM STATE]")
        print(f"Stack Residue: {self.stack}")
        print(f"Global Space:  {self.current_memory}")
        print(f"Physical RAM:  {self.memory}\n")

    def get_var_addr(self, name: str, line: int):
        if self.call_stack and name in self.call_stack[-1].env:
            return self.call_stack[-1].env[name]
        if name in self.global_env:
            return self.global_env[name]
        raise VMError(f"Runtime Error at line {line}: Variable '{name}' not found natively in memory scopes.")

    def read_var(self, name: str, line: int):
        addr = self.get_var_addr(name, line)
        return self.memory.get(addr, 0)

    def write_var(self, name: str, val: int):
        addr = None
        if self.call_stack:
            frame_env = self.call_stack[-1].env
            if name not in frame_env and name in self.global_env:
                # Assigning to a global from inside a function writes the global, as in C.
                # (Parameters and local declarations are always bound in the frame first.)
                self.memory[self.global_env[name]] = val
                return
            if name not in frame_env:
                frame_env[name] = self.next_stack_addr
                self.next_stack_addr += 1
            addr = frame_env[name]
        else:
            if name not in self.global_env:
                self.global_env[name] = self.next_stack_addr
                self.next_stack_addr += 1
            addr = self.global_env[name]
        self.memory[addr] = val

    def step(self) -> bool:
        """Run one instruction. After a runtime error every later step re-raises that error:
        the faulting instruction may have half-run, so running on would report nonsense."""
        if self.error is None:
            try:
                return self._step()
            except VMError as e:
                self.error = e
            except Exception as e:  # a VM bug or bad IR: report it like any runtime error, so every caller handles it
                self.error = VMError(f"Runtime Error at line {self.instructions[self.ip].line}: internal error: {type(e).__name__}: {e}")
                self.error.__cause__ = e
        raise self.error

    def _step(self) -> bool:
        if self.ip >= len(self.instructions):
            return False
            
        inst = self.instructions[self.ip]
        opcode = inst.opcode
        operand = inst.operand
        line = inst.line

        self.steps += 1
        if self.max_steps is not None and self.steps > self.max_steps:
            raise VMError(f"Runtime Error at line {line}: stopped after {self.max_steps} steps "
                          "(possible infinite loop; max_steps limits each run).")

        if len(self.trace_logs) < self.trace_limit:
            self.trace_logs.append({
                "ip": self.ip,
                "opcode": opcode,
                "operand": operand if operand is not None else "",
                "stack": list(self.stack),
                "memory": self.current_memory,
            })

        if opcode == "HALT":
            self.ip = len(self.instructions)  # past the end, so every "ip >= len" check sees a finished program
            return False

        # --- Base Instructions ---
        elif opcode == "ALLOC_VAR":
            if not self.stack:
                 raise VMError(f"Runtime Error at line {line}: missing size for ALLOC_VAR")
            size = int(self.stack.pop())
            if size < 0:  # a variable-length array `int a[n]` with n < 0 would move the stack back over live cells
                raise VMError(f"Runtime Error at line {line}: array size {size} is negative.")
            frame = self.call_stack[-1] if self.call_stack else None
            env, sizes = (frame.env, frame.sizes) if frame else (self.global_env, self.global_sizes)
            old, old_size = env.get(operand), sizes.get(operand)
            if old is not None and old_size is not None and (old_size >= size or old + old_size == self.next_stack_addr):
                # The same declaration again (the next pass of a loop body). As in C, the block's
                # object reuses its storage; a shadowing declaration has its own name (x#2). A
                # variable-length array that grew is extended in place when its cells are the newest.
                # ponytail: if later declarations sit above it, a grown array still takes new cells
                addr = old
                if size > old_size:
                    if addr + size > HEAP_BASE:
                        raise VMError(f"Runtime Error at line {line}: stack overflow (variables would run into the heap at {HEAP_BASE}).")
                    self.next_stack_addr = addr + size
                    sizes[operand] = size
            else:
                addr = self.next_stack_addr
                if addr + size > HEAP_BASE:
                    what = "stack overflow" if frame else "out of memory for global variables"
                    raise VMError(f"Runtime Error at line {line}: {what} (variables would run into the heap at {HEAP_BASE}).")
                self.next_stack_addr += size
                sizes[operand] = size
            self.stack.append(addr)
            
        elif opcode == "BIND_VAR":
            addr = self.stack.pop()
            if self.call_stack:
                self.call_stack[-1].env[operand] = addr
            else:
                self.global_env[operand] = addr

        elif opcode == "LOAD_CONST":
            try:
                self.stack.append(wrap32(int(operand)))
            except ValueError:
                self.stack.append(operand)
            
        elif opcode == "LOAD_VAR":
            val = self.read_var(operand, line)
            self.stack.append(val)
            
        elif opcode == "STORE":
            if not self.stack:
                raise VMError(f"Runtime Error at line {line}: Stack underflow assigning to '{operand}'.")
            val = self.stack.pop()
            self.write_var(operand, val)
            
        elif opcode == "LOAD_ADDR":
            addr = self.get_var_addr(operand, line)
            self.stack.append(addr)
            
        elif opcode == "LOAD_PTR":
            if not self.stack:
                 raise VMError(f"Runtime Error at line {line}: missing pointer for LOAD_PTR")
            addr = self.stack.pop()
            self.stack.append(self.memory.get(addr, 0))
            
        elif opcode == "STORE_PTR":
            if len(self.stack) < 2:
                 raise VMError(f"Runtime Error at line {line}: stack underflow for STORE_PTR")
            addr = self.stack.pop()
            val = self.stack.pop()
            self.memory[addr] = val
            
        elif opcode == "MALLOC":
            size = self.stack.pop()
            if size < 0 or self.heap_addr + size > 2**31 - 1:
                # NULL, as C's malloc gives for an impossible size: never move the heap back, and never
                # hand out addresses that 32-bit pointer arithmetic (ADD wraps) cannot reach
                self.stack.append(0)
            else:
                self.stack.append(self.heap_addr)
                self.heap_addr += size
            
        elif opcode == "FREE":
            addr = self.stack.pop()
            self.stack.append(0)  # free() has no value; push a placeholder like any call

        elif opcode == "POP":
            if not self.stack:
                raise VMError(f"Runtime Error at line {line}: stack underflow discarding a value.")
            self.stack.pop()

        elif opcode == "NOT":
            if not self.stack:
                 raise VMError(f"Runtime Error at line {line}: missing operand for NOT")
            val = self.stack.pop()
            self.stack.append(1 if val == 0 else 0)

        elif opcode in ("UPDATE_PREFIX", "UPDATE_POSTFIX"):
            if not self.stack:
                 raise VMError(f"Runtime Error at line {line}: missing address for UPDATE")
            addr = self.stack.pop()
            old_val = self.memory.get(addr, 0)
            new_val = wrap32(old_val + int(operand))
            self.memory[addr] = new_val
            if opcode == "UPDATE_PREFIX":
                self.stack.append(new_val)
            else:
                self.stack.append(old_val)

        # --- Mathematical Pipeline ---
        elif opcode in ("ADD", "SUB", "MUL", "DIV", "EQ", "LT", "GT", "NEQ", "LTE", "GTE"):
            if len(self.stack) < 2:
                raise VMError(f"Runtime Error at line {line}: Math Error underflow Operator '{opcode}'.")
            if opcode == "DIV" and self.stack[-1] == 0:  # before popping, so the state shows the operands
                raise VMError(f"Runtime Error at line {line}: Cannot divide by explicit zero bounds.")

            right = self.stack.pop()
            left = self.stack.pop()

            if opcode == "ADD": self.stack.append(wrap32(left + right))
            elif opcode == "SUB": self.stack.append(wrap32(left - right))
            elif opcode == "MUL": self.stack.append(wrap32(left * right))
            elif opcode == "DIV": self.stack.append(c_div(left, right))
            
            # Logic comparators natively wrap to integers simulating standard C environments natively 
            elif opcode == "EQ": self.stack.append(1 if left == right else 0)
            elif opcode == "NEQ": self.stack.append(1 if left != right else 0)
            elif opcode == "LT": self.stack.append(1 if left < right else 0)
            elif opcode == "LTE": self.stack.append(1 if left <= right else 0)
            elif opcode == "GT": self.stack.append(1 if left > right else 0)
            elif opcode == "GTE": self.stack.append(1 if left >= right else 0)

        # --- Control Flow Sub-routines ---
        elif opcode == "JMP":
            self.ip = int(operand)
            return True
            
        elif opcode == "JMP_IF_FALSE":
            if not self.stack:
                raise VMError(f"Runtime Error at line {line}: Missing conditional flag on stack evaluation branch.")
            flag = self.stack.pop()
            if flag == 0:
                self.ip = int(operand)
                return True

        # --- Functional Hardware Routing ---
        elif opcode == "CALL":
            if len(self.call_stack) >= MAX_CALL_DEPTH:
                raise VMError(f"Runtime Error at line {line}: stack overflow: more than {MAX_CALL_DEPTH} nested calls.")
            self.call_stack.append(CallFrame(return_ip=self.ip + 1, stack_addr=self.next_stack_addr))
            self.ip = int(operand)
            return True
            
        elif opcode == "RET":
            if not self.call_stack:
                self.ip = len(self.instructions)  # a top-level return ends the program, like HALT
                return False
            
            frame = self.call_stack.pop()
            self.next_stack_addr = frame.stack_addr  # the callee's cells are free again, as on a real stack
            self.ip = frame.return_ip
            return True
                
        elif opcode == "PRINT":
            count = int(operand)
            args = []
            for _ in range(count):
                args.append(self.stack.pop())
            args.reverse()
            
            fmt_str = str(args[0])
            if fmt_str.startswith('"') and fmt_str.endswith('"'):
                fmt_str = fmt_str[1:-1]
            
            fmt_str = c_format(fmt_str, args[1:])
            self.stdout.append(fmt_str)
            self.stack.append(len(fmt_str))  # printf returns the number of characters written
            
        else:
            raise VMError(f"Hardware Fault at line {line}: Unknown Opcode '{opcode}'.")

        self.ip += 1
        return True

    def execute(self, show_trace: bool = False):
        while self.step():
            pass
        if show_trace:
            self.print_trace()

    def continue_execution(self) -> str:
        """
        Executes natively until a breakpoint is matched or the VM halts securely.
        Returns: 'BREAKPOINT', 'HALTED', or 'PAUSED' (pause_requested was set)
        """
        self.pause_requested = False
        # Resuming steps over the breakpoint we are stopped on. Before anything has run, a
        # breakpoint on the first instruction has not been reached yet, so it is hit (once).
        if self.ip in self.breakpoints and (self.steps or self.hit_breakpoint):
            if not self.step():
                return "HALTED"

        while self.ip < len(self.instructions):
            if self.ip in self.breakpoints:
                self.hit_breakpoint = True
                return "BREAKPOINT"
            if self.pause_requested:
                return "PAUSED"
            if not self.step():
                return "HALTED"
                
        return "HALTED"


def main():
    pass

if __name__ == "__main__":
    main()
