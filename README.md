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
| Types | `int`, `int*`, `int**`, …; `struct` with `int` / `int*` fields; arrays `int a[5]`; variable-length arrays `int a[n]` | `char`, `void`, `float` and other types; declaring a `struct S*` variable |
| Functions | `int` / `int*` parameters and returns, recursion | Prototypes, or calling a function defined further down the file |
| Statements | `if` / `else if` / `else`, `while`, `for` (including `for (int i = 0; …)`), `break`, `continue`, `return` | `do`–`while`, `switch`; an assignment as the `for` update (`i = i + 1`; write `i++`) |
| Operators | `+ - * /` (integer division that floors, so `(0 - 5) / 2` is `-3` where C gives `-2`); `== != < <= > >=`; `&& \|\| !` (short-circuit); prefix/postfix `++ --`; `&`, `*`, `[]`, `.` | `%`, unary minus (write `0 - 5`), `+=` and other compound assignments, bitwise operators, `?:`. `->` is parsed but unusable without struct pointers |
| Built-ins | `printf` (only `%d` is substituted), `malloc(n)`, `free(p)` | The rest of libc |
| Source | `//` comments | `/* */` comments, `#include` and the rest of the preprocessor |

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

`POST /run` (or **Run** in the web IDE) returns `stdout: ["120\n"]` after 65 VM steps. The compiler emits 26 instructions:

<details>
<summary>Generated IR (from <code>POST /compile</code>)</summary>

```text
000  JMP 16            ; skip over fact's body
001  STORE n           ; prologue: pop argument into the new frame
002  LOAD_VAR n
003  LOAD_CONST 1
004  LTE
005  JMP_IF_FALSE 8    ; back-patched target
006  LOAD_CONST 1
007  RET
008  LOAD_VAR n
009  LOAD_VAR n
010  LOAD_CONST 1
011  SUB
012  CALL 1            ; recursive call, linked to fact's entry
013  MUL
014  RET
015  RET               ; implicit return at end of function
016  JMP 24            ; skip over main's body
017  LOAD_CONST %d\n
018  LOAD_CONST 5
019  CALL 1
020  PRINT 2           ; printf with 2 stack arguments
021  LOAD_CONST 0
022  RET
023  RET
024  CALL 17           ; implicit call to main
025  HALT
```
</details>

The CLI debugger, with a breakpoint on the `MUL` at instruction 13:

```text
$ python cli.py fact.c
Success! Passed 4 Compilation Stages.
Yielded 26 runtime opcodes safely into internal Virtual Machine.
(minic) break 13
Breakpoint successfully mapped to instruction 13: 'MUL'
(minic) run
*** Breakpoint Hit natively at instruction [13] ***
[Stack]:  ['%d\\n', 5, 4, 3, 2, 1]
---> [013] MUL
(minic) print n
n = 2
```

The operand stack shows the recursion unwinding. It holds `printf`'s format string, then each pending left operand `n` (5, 4, 3, 2), then the `1` returned by `fact(1)`. The current frame is `fact(2)`.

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
npm install
npm run dev                            # expects the API at http://127.0.0.1:8000 (hard-coded in src/App.jsx)
```

In the IDE:
- **Compile** only reports the IR instruction count (or the error). **Run** executes the program and fills the panels. **Debug** starts a step-debugging session.
- Click a line number to toggle a breakpoint. The IDE maps it to the first IR instruction for that line and syncs it over the WebSocket.
- **Step**, **Continue** and **Stop** drive the VM. When **Continue** reaches the end, the IDE ends the session without showing the output printed during that run, so use **Run** to see a program's full output.
- The panels show stdout, the current frame's variables, the operand stack and a log.

## Usage

| CLI command | What it does |
|---|---|
| `compile <file.c>` | Run the full pipeline and load the bytecode into the VM |
| `list` | Print the IR, with the current instruction and breakpoints marked |
| `break <n>` | Set a breakpoint at IR instruction `n` (an index from `list`, not a source line) |
| `step` / `run` / `continue` | Execute one instruction / run until the next breakpoint |
| `print <var>` / `stack` | Show a variable in the current frame / the operand stack |

| Endpoint | Purpose |
|---|---|
| `POST /compile` | Tokens, an AST printout and IR, or an `error` message with the source line |
| `POST /run` | Run to completion. Returns stdout, a per-step trace, the final stack and memory |
| `POST /debug/start` | Create a debug session and return `session_id` plus the IR with source lines |
| `WS /debug/ws/{id}` | Actions `step`, `continue` and `sync_breakpoints`. Replies with `ip`, stack, memory and stdout |
| `POST /debug/step` · `/debug/continue` · `/debug/break` · `/debug/breakpoints/sync`, `GET /debug/state/{id}` | REST equivalents of the debugger actions |
| `POST /debug/ai-analyze` | Rule-based "Auto Debug" checks (see limitations). The path name predates the rename |

```bash
curl -s -X POST http://127.0.0.1:8000/compile -H "Content-Type: application/json" \
  -d '{"source_code": "int main() { int a = 5 return a; }"}'
# "error": "Syntax Error at line 1, col 24: Expected ';' after variable declaration. Found 'return'."
```

## Testing

```bash
python -m unittest test_suite -v       # 12 tests, all passing
```

[`test_suite.py`](test_suite.py) covers:
- arithmetic and operator precedence
- lexer, parse and semantic errors: an unknown symbol, a missing `;`, unbalanced parentheses, undeclared and duplicate variables
- division by zero at runtime
- empty and whitespace-only programs

All 12 tests compile top-level statements only. Functions, recursion, pointers, structs, loops, the API and the frontend have no automated tests yet. The example above and the subset table were checked with manual probe programs. There is no CI.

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
heuristic_analyzer.py      # rule-based "Auto Debug"
api.py                     # FastAPI REST + WebSocket debug sessions
exceptions.py              # CompilerError hierarchy
test_suite.py              # unittest suite
frontend/src/App.jsx       # React + Monaco IDE
```

## Technical implementation

**Jump back-patching.** `if`, `while` and `for` emit a `JMP_IF_FALSE 0` placeholder and patch its operand once the target index is known. Loops push a list onto `loop_break_stack` and patch every `break` jump to the loop's exit. A `continue` inside a `for` loop is patched to the update step, not the condition ([`ir_generator.py`](ir_generator.py)).

**Short-circuit evaluation.** `&&` and `||` compile to conditional jumps, not to a boolean operator. In `z != 0 && 10 / z > 1` with `z = 0`, the division never runs.

**Calls and frames.** A function body is skipped with a leading `JMP`, and its entry index is recorded for linking. The prologue `STORE`s arguments into a fresh frame in reverse order. `CALL` pushes a `CallFrame` holding the return address, and `RET` pops it ([`virtual_machine.py`](virtual_machine.py)).

**Memory model.** Variables, arrays and struct fields are integer addresses in one dictionary: stack cells start at 1000 and the heap at 5000. This makes `&x`, `*p`, `a[i]` and `p.x` plain address arithmetic, using `LOAD_ADDR`, `LOAD_PTR` and `STORE_PTR` with the field offsets computed in `semantic.py`.

## Design decisions & trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| Hand-written lexer and recursive-descent parser | Each phase is readable and debuggable. Error messages carry the line and column | More code than a parser generator. A new precedence level means a new function |
| Stack-based bytecode IR | Simple code generation with no register allocation. Every instruction is easy to show in a debugger | Not native code, and slower than a register IR |
| Flat dictionary memory with bump allocation | Pointers, arrays and structs reduce to integer addresses that are easy to inspect | No bounds checks. Frame cells are never reclaimed, and `free` does nothing |
| Standard-library-only compiler core | The compiler and VM run with no dependencies. FastAPI is needed only for the web layer | No reuse of existing tooling such as `pycparser` |
| WebSocket for the web debugger | Step, continue and breakpoint sync work without polling, and the server holds the VM state | Sessions live in one process's memory |
| Rule-based "Auto Debug" | Offline and deterministic, and it reuses the compiler's own AST | Only two patterns, with known false positives |

## Limitations & future work

These are known bugs and gaps, each reproduced with a probe program:

- **Operand-stack residue.** Expression statements such as `i++` in a `for` update, or a call used as a statement, push a value that is never popped ([`ir_generator.py`](ir_generator.py), `visit_ForStatement`, `visit_FunctionCall`). Usually this is harmless. But a function with a `for (…; i++)` loop, called inside `printf(...)`, prints the wrong value: `3` instead of `6`. Assigning the result to a variable first avoids it. The fix is to add a `POP` opcode after expression statements.
- **Globals assigned inside functions.** `write_var` creates a new local when the name isn't in the current frame ([`virtual_machine.py`](virtual_machine.py), lines 66–78). After `int g = 0; int setg() { g = 5; return 0; }`, `g` stays `0`.
- **`HALT` doesn't advance `ip`.** As a result:
  - The CLI's `run`/`continue` never returns once the program ends ([`debugger.py`](debugger.py), line 71). Stop at a breakpoint, or use `/run` or the web IDE.
  - `/debug/step` never reports `HALTED`.
  - The CLI doesn't print `printf` output.
- **Optimizer only folds top-level statements.** `ConstantFolder.generic_visit` returns function, block, `if` and `while` nodes unchanged ([`optimizer.py`](optimizer.py), lines 20–22), so `int a = 2 + 3;` inside `main` still emits `ADD`.
- **"Auto Debug" is two heuristic rules, not AI.** [`heuristic_analyzer.py`](heuristic_analyzer.py) guesses infinite `while` loops and division by a literal zero, then patches the source as text. It has false positives:
  - It ignores `i++` and `for` loops, so it flags `while (i < 3) { i++; }` as infinite and injects `i = i + 1;`.
  - The division fix runs `replace("0", "1")` on a whole line, which turns `int big = 100; int z = 0;` into `int big = 111; int z = 1;`.
  - The UI and the endpoint name still say "AI".
- **Shallow type checking.** `visit_BinaryOp` returns `INT` for every operand pair ([`semantic.py`](semantic.py), lines 185–189). Functions must also be defined before they are used, so the linker's forward-reference path is never reached.
- **API is for localhost only.** `/run` has no step limit, so an infinite loop ties up a worker. The trace copies all memory on every step, debug sessions are never evicted, and CORS allows `*` with credentials ([`api.py`](api.py)).
- **Frontend housekeeping.** The "Function Call Stack" panel actually shows the operand stack. The `JSCPP` dependency and `frontend/test_jscpp*.mjs` are unused leftovers, and `frontend/README.md` is still the Vite template.
- **Next:** fix the bugs above; add tests for functions, pointers, structs and loops, plus a GitHub Actions workflow; support `%`, unary minus and `/* */` comments; put a step limit on `/run`.

## License

MIT — see [LICENSE](LICENSE).
