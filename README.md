# Mini C Compiler, VM & Debugger

> A from-scratch compiler for a C subset in Python: lexer, parser, IR and a stack VM, with a CLI and a web step-debugger.

![Python](https://img.shields.io/badge/python-3-0ea5e9)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSocket-0ea5e9)
![React](https://img.shields.io/badge/React%2019-Monaco-0ea5e9)

<!-- TODO: add GIF of the web IDE paused at a gutter breakpoint (memory + stack panels visible) at docs/screenshots/web-ide-debug.gif -->

> [!NOTE]
> This is an educational compiler. Every phase is hand-written, and nothing calls `gcc`. The output is not native code: it is human-readable stack bytecode, which a Python virtual machine runs one instruction at a time so that each step can be inspected.

## Problem

`gcc` hides everything between source code and a running binary, and `gdb` shows the result at the machine level. Seeing how one line of C becomes tokens, then an AST, then bytecode and finally stack operations is hard with those tools. That is exactly the part a compiler-design course asks you to understand.

## Solution

Each classic compiler phase is a small, separate Python module that uses only the standard library:
- a lexer
- a recursive-descent parser
- constant folding
- semantic analysis
- IR generation with jump back-patching and call linking
- a stack VM with call frames and a flat memory model

The VM exposes its instruction pointer, operand stack and variables after every step. Three front ends drive it:
- a `cmd`-based CLI debugger
- a FastAPI service with a WebSocket step/continue/breakpoint protocol
- a React + Monaco web IDE in which clicking a line number sets a breakpoint

## Supported C subset

Every row below was checked by compiling and running a small probe program (Python 3.12).

| Area | Supported | Not supported (yet) |
|---|---|---|
| Types | 32-bit `int` that wraps on overflow, as with gcc (constants above `INT_MAX` wrap too, where gcc would make them `long long`); `int*`, `int**`, …; `struct` with `int` / `int*` fields; arrays `int a[5]`; variable-length arrays `int a[n]` | `char`, `void`, `float` and other types; declaring a `struct S*` variable; arrays of structs and assigning or initialising a whole struct (rejected with an error) |
| Functions | `int` / `int*` parameters and returns, recursion | Prototypes, or calling a function defined further down the file |
| Statements | `if` / `else if` / `else`, `while`, `for` (including `for (int i = 0; …)` and `i = i + 1` as the update), `break`, `continue`, `return`; `{ }` blocks with C block scope | `do`–`while`, `switch`; assignment as an expression (`a = b = 0`, `f(x = 1)`) |
| Operators | `+ - * /` (integer division truncates toward zero, as in C); `== != < <= > >=`; `&& \|\| !` (short-circuit); prefix/postfix `++ --`; `&`, `*`, `[]`, `.`; pointer arithmetic on `int` pointers (`p + 1`, `p - q`), and arrays decay to pointers | `%`, unary minus (write `0 - 5`) and unary `+`, `+=` and other compound assignments, bitwise operators, `?:`, the comma operator. `->` works on struct-pointer expressions such as `(&s)->x`, but struct pointer variables cannot be declared |
| Built-ins | `printf` with `%d`, `%%` and the escapes `\n \t \\ \"`; `malloc(n)` (`n` cells, assignable to any pointer); `free(p)` | Other `printf` conversions; the rest of libc |
| Source | `//` comments; decimal and octal (`010`) integer constants; string literals as `printf` formats | `/* */` comments, hex constants, `#include` and the rest of the preprocessor |

## Example: from C to bytecode to a paused debugger

```c
int fact(int n) {
    if (n <= 1) { return 1; }
    return n * fact(n - 1);
}

int main() {
    printf("%d\n", fact(5));
    return 0;
}
```

`POST /run` (or **Run** in the web IDE) returns `stdout: ["120\n"]` after 82 VM steps. The compiler emits 33 instructions:

<details>
<summary>Generated IR (from <code>POST /compile</code>)</summary>

```text
000  JMP 20            ; skip over fact's body
001  LOAD_CONST 1      ; prologue: one cell for parameter n ...
002  ALLOC_VAR n
003  BIND_VAR n        ; ... bound in the callee's frame
004  STORE n           ; pop the argument into it
005  LOAD_VAR n
006  LOAD_CONST 1
007  LTE
008  JMP_IF_FALSE 11   ; back-patched target
009  LOAD_CONST 1
010  RET
011  LOAD_VAR n
012  LOAD_VAR n
013  LOAD_CONST 1
014  SUB
015  CALL 1            ; recursive call, linked to fact's entry
016  MUL
017  RET
018  LOAD_CONST 0      ; implicit `return 0` at the end of a function
019  RET
020  JMP 30            ; skip over main's body
021  LOAD_CONST "%d\n"
022  LOAD_CONST 5
023  CALL 1
024  PRINT 2           ; printf with 2 stack arguments; pushes the character count
025  POP               ; printf(...) is a statement, so its value is discarded
026  LOAD_CONST 0
027  RET
028  LOAD_CONST 0
029  RET
030  CALL 21           ; implicit call to main
031  POP
032  HALT
```
</details>

The CLI debugger, with a breakpoint on the `MUL` at instruction 16:

```text
$ python cli.py fact.c
Success! Passed 4 Compilation Stages.
Yielded 33 runtime opcodes safely into internal Virtual Machine.
(minic) break 16
Breakpoint successfully mapped to instruction 16: 'MUL'
(minic) run
*** Breakpoint Hit natively at instruction [16] ***
[Stack]:  ['"%d\\n"', 5, 4, 3, 2, 1]
---> [016] MUL
(minic) print n
n = 2
(minic) continue
*** Breakpoint Hit natively at instruction [16] ***
[Stack]:  ['"%d\\n"', 5, 4, 3, 2]
---> [016] MUL
```

The operand stack shows the recursion unwinding. It holds `printf`'s format string, then each pending left operand `n` (5, 4, 3, 2), then the `1` returned by `fact(1)`. The current frame is `fact(2)`. After `continue`, `fact(2)` has returned `2` and the next `MUL` belongs to `fact(3)`.

## Architecture

```mermaid
flowchart LR
    SRC[C source] --> LEX["Lexer<br/>lexer.py"] -->|tokens| PAR["Recursive-descent parser<br/>mini_parser.py"]
    PAR -->|AST| OPT["Constant folder<br/>optimizer.py"] --> SEM["Semantic analyser<br/>semantic.py"]
    SEM --> IRG["IR generator + linker<br/>ir_generator.py"] -->|stack bytecode| VM["Stack VM<br/>virtual_machine.py"]
    SRC -.-> HA["Rule-based checks<br/>heuristic_analyzer.py"]
    VM --> CLI["CLI debugger<br/>cli.py · debugger.py"]
    VM --> API["FastAPI REST + WebSocket<br/>api.py"]
    HA --> API
    API <--> WEB["React + Monaco IDE<br/>frontend/"]
```

Every phase after the parser is a visitor over the AST classes in [`ast_nodes.py`](ast_nodes.py). The lexer, parser, semantic analyser and VM raise typed `CompilerError` subclasses ([`exceptions.py`](exceptions.py)) that carry the source line, so errors point back to the source. The heuristic analyser re-parses the source on its own and only returns suggested source text. It is not part of the compile pipeline.

## Getting started

### Prerequisites
Python 3. The compiler and VM need only the standard library. Node.js `^20.19.0` or `>=22.12.0` (required by Vite 8) with npm is needed for the web IDE.

### Backend and CLI
```bash
git clone https://github.com/Paarth01/C-Code-Compiler-and-Debugger.git
cd C-Code-Compiler-and-Debugger
pip install -r requirements.txt        # FastAPI, Uvicorn, Pydantic (web layer only)
python cli.py fact.c                   # optional, interactive CLI debugger (save the example above as fact.c); `quit` exits
uvicorn api:app --reload               # API on http://127.0.0.1:8000, docs at /docs; keep it running
```

### Web IDE
In a second terminal, while the API runs:
```bash
cd frontend
npm ci
npm run dev                            # http://localhost:5173; expects the API at http://127.0.0.1:8000 (set VITE_API_BASE to change)
```

In the IDE:
- **Compile** only reports the IR instruction count (or the error). **Run** executes the program and fills the panels. **Debug** starts a step-debugging session.
- Click a line number to toggle a breakpoint. The IDE maps it to the first IR instruction for that line and syncs it over the WebSocket.
- **Step**, **Continue** and **Stop** drive the VM. When the program ends, the IDE shows its output and closes the session.
- **Check Code** runs the two rule-based checks (see below) and, when it can place one safely, shows a suggested edit next to the editor.
- The panels show stdout, the current frame's variables, the operand stack and a log.

## Usage

| CLI command | What it does |
|---|---|
| `compile <file.c>` | Run the full pipeline and load the bytecode into the VM |
| `list` | Print the IR, with the current instruction and breakpoints marked |
| `break <n>` | Set a breakpoint at IR instruction `n` (an index from `list`, not a source line) |
| `step` / `run` / `continue` | Execute one instruction / run until the next breakpoint or the end, printing the program's output as it appears |
| `print <var>` / `stack` | Show a variable in the current frame / the operand stack |
| `quit`, `exit`, end of input | Leave. Ctrl-C during `run` or `continue` pauses between two instructions instead |

| Endpoint | Purpose |
|---|---|
| `POST /compile` | Tokens, an AST printout and IR, or an `error` message with the source line |
| `POST /run` | Run to completion (at most 1,000,000 VM steps). Returns stdout, a per-step trace (first 10,000 steps, `trace_truncated` says if more ran), the final stack and memory |
| `POST /debug/start` | Create a debug session and return `session_id` plus the IR with source lines |
| `WS /debug/ws/{id}` | Actions `step`, `continue` and `sync_breakpoints`. Replies with `status` (`STEP`, `BREAKPOINT`, `HALTED` or `ERROR`), `ip`, stack, memory and stdout |
| `POST /debug/step` · `/debug/continue` · `/debug/break` · `/debug/breakpoints/sync`, `GET /debug/state/{id}` | REST equivalents of the debugger actions. A runtime error returns `400` with the state and the output so far; a second request while one is running returns `409` |
| `POST /debug/check` | Rule-based checks: a loop whose condition never changes, division by zero. Returns `explanation` and `fixed_code` |

```bash
curl -s -X POST http://127.0.0.1:8000/compile -H "Content-Type: application/json" \
  -d '{"source_code": "int main() { int a = 5 return a; }"}'
# "error": "Syntax Error at line 1, col 24: Expected ';' after variable declaration. Found 'return'."
```

## Testing

```bash
pip install httpx                      # only for test_api.py (FastAPI's TestClient); it is skipped without it
python -m unittest discover -v         # 170 tests
```

| File | Covers |
|---|---|
| [`test_suite.py`](test_suite.py) | arithmetic and precedence; lexer, parse and semantic errors; division by zero; empty programs |
| [`test_programs.py`](test_programs.py) | whole programs: functions, recursion, globals and shadowing, loops, constant folding, C division, 32-bit wrap-around, the CLI debugger |
| [`test_language.py`](test_language.py) | block scope, `for (int i …)` scope, pointer arithmetic and array decay, string and octal literals, rejected struct forms; expected output taken from gcc 6.3 |
| [`test_vm.py`](test_vm.py) | breakpoints, step limit, stack/heap separation, faults that end the program, the CLI on end-of-input |
| [`test_analyzer.py`](test_analyzer.py) | the rule-based checks: false positives, edits that must compile and run, edits that must not be offered |
| [`test_api.py`](test_api.py) | REST and WebSocket debugging, step limit, trace cap, session eviction and locking, CORS, error replies |

Each regression test names the bug it guards. GitHub Actions ([`ci.yml`](.github/workflows/ci.yml)) runs the tests, and lints and builds the front end, on every pull request and every push to `main`. The branch was also reviewed by comparing Mini C's output with gcc 6.3 on generated programs.

## Project structure

```
lexer.py  tokens.py        # scanner with line/column tracking
mini_parser.py             # recursive descent, one function per precedence level
ast_nodes.py               # AST node classes + tree printer
optimizer.py               # constant folding
semantic.py                # scopes, declarations, arity, struct field offsets
ir_generator.py            # stack IR, back-patched jumps, break/continue stacks, call linking
virtual_machine.py         # call frames, flat memory, bump-pointer heap, breakpoints, trace
debugger.py  cli.py        # cmd.Cmd debugger and CLI
heuristic_analyzer.py      # rule-based checks behind "Check Code"
api.py                     # FastAPI REST + WebSocket debug sessions
exceptions.py              # CompilerError hierarchy
test_*.py                  # unittest suites (see Testing)
frontend/src/App.jsx       # React + Monaco IDE
.github/workflows/ci.yml   # tests + front-end build
```

## Technical implementation

**Jump back-patching.** `if`, `while` and `for` emit a `JMP_IF_FALSE 0` placeholder and patch its operand once the target index is known. Loops push a list onto `loop_break_stack` and patch every `break` jump to the loop's exit. A `continue` inside a `for` loop is patched to the update step, not the condition ([`ir_generator.py`](ir_generator.py)).

**Short-circuit evaluation.** `&&` and `||` compile to conditional jumps, not to a boolean operator. In `z != 0 && 10 / z > 1` with `z = 0`, the division never runs.

**Calls and frames.** A function body is skipped with a leading `JMP`, and its entry index is recorded for linking. `CALL` pushes a `CallFrame` holding the return address. The prologue gives each parameter a new cell in that frame (`ALLOC_VAR`, `BIND_VAR`) and `STORE`s the arguments into them in reverse order, so a parameter never aliases a global of the same name. `RET` pops the frame and leaves exactly one return value (`0` when the function has none); an expression statement such as `f();` or `i++;` ends with `POP`, so the operand stack is empty after every statement ([`ir_generator.py`](ir_generator.py), [`virtual_machine.py`](virtual_machine.py)).

**Memory model.** Variables, arrays and struct fields are integer addresses in one dictionary: globals and stack cells start at 1000 and the heap at 100,000,000 (the dictionary is sparse, so the gap costs nothing). This makes `&x`, `*p`, `a[i]` and `p.x` plain address arithmetic, using `LOAD_ADDR`, `LOAD_PTR` and `STORE_PTR` with the field offsets computed in `semantic.py`. `RET` releases the callee's cells. A declaration that runs again, on the next pass of a loop, reuses its cells, so `ALLOC_VAR` carries the variable's name. If the stack would reach the heap, or calls nest more than 100,000 deep, the VM stops with a stack-overflow error instead of overwriting `malloc`'d memory.

**Block scope.** The VM keeps one flat name-to-address table per call. So the IR generator gives a declaration that hides a visible name (an outer local, a parameter or a global) an internal name such as `x#2`, and after the closing brace `x` means the outer variable again.

## Design decisions & trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| Hand-written lexer and recursive-descent parser | Each phase is readable and debuggable. Error messages carry the line and column | More code than a parser generator. A new precedence level means a new function |
| Stack-based bytecode IR | Simple code generation with no register allocation. Every instruction is easy to show in a debugger | Not native code, and slower than a register IR |
| Flat dictionary memory with bump allocation | Pointers, arrays and structs reduce to integer addresses that are easy to inspect | No bounds checks, and `free` does nothing. A function's cells are released only when it returns |
| Standard-library-only compiler core | The compiler and VM run with no dependencies. FastAPI is needed only for the web layer | No reuse of existing tooling such as `pycparser` |
| WebSocket for the web debugger | Step, continue and breakpoint sync work without polling, and the server holds the VM state | Sessions live in one process's memory |
| Rule-based checks, not AI | Offline and deterministic, and they reuse the compiler's own AST | Only two patterns, and they miss many cases (see limitations) |

## Limitations & future work

- **A subset of C.** The table above lists what is missing. Functions must be defined before they are called, and assignment is a statement, not an expression.
- **Partial type checking.** [`semantic.py`](semantic.py) checks declarations, scopes, arity, struct fields, pointer arithmetic and assignments. Initialisers in declarations and call arguments are not type-checked, so `int *p = 5;` and passing an `int` to an `int*` parameter both compile.
- **Memory.** There are no bounds checks, and `free` does nothing. An uninitialised local reads whatever its cell last held (in a loop, the previous pass's value), as in C, but not always the garbage gcc would show. A variable-length array that grows on each pass of a loop takes new cells when other declarations follow it in the same block. `INT_MIN / -1` wraps instead of trapping.
- **Run limits.** The API stops a run or a debug session after 1,000,000 VM steps with a "stopped after N steps" error. The CLI has no step limit, and Ctrl-C pauses it. Calls nest at most 100,000 deep everywhere.
- **The API is a local development server.** It has no authentication, and sessions live in one process. At most `MINIC_MAX_SESSIONS` (default 50) are kept, and the least recently used is evicted. A session serves one request at a time, and a second one gets `409` (or an `ERROR` reply on the WebSocket).
- **The rule-based checks are heuristics.** [`heuristic_analyzer.py`](heuristic_analyzer.py) reports only the first issue it finds, and its edit fixes only that one:
  - It ignores reachability, so `if (0) { x = 1 / 0; }` is still flagged.
  - It checks a loop body as if for the first iteration only, and assumes a loop may run zero times, so a `return` inside a loop does not guard the code after it.
  - It trusts a test only when the test rules out 0: `if (d)`, `if (d != 0)`, `d > 0`, the `else` of `if (d == 0)`, the right side of `d != 0 && …`, and code after `if (d == 0) return …;`. Tests are matched by variable name and scope, not by value.
  - It offers an edit only when one token can be changed safely: the `0` right after the reported `/`, or the `0` in `d = 0;`. It offers no edit when a `continue` could skip the added line, or when the loop body declares its own copy of the loop variable.
- **Next:** `%`, unary minus and compound assignment; `/* */` comments; `char` and string variables; function prototypes.

## License

MIT — see [LICENSE](LICENSE).
