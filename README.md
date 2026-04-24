# Mini C Compiler & Virtual Machine Architecture

A completely modular, top-down parsing compiler stack explicitly supporting imperative control-flows seamlessly integrated with a localized Turing-complete nested execution framework.

## ⚠️ The Problem
Traditionally, understanding the gap between "code" written in a text editor and true hardware evaluations feels opaque. Building dynamic C execution frameworks generally relies on rigid, large-scale third-party backends limiting deep customization loops. There is a lack of accessible platforms that trace lexical telemetry cleanly across recursive syntax rules down into dynamically debuggable execution models tracking call stacks dynamically natively.

## 💡 The Solution
The **Mini C Engine** solves this by abstractly constructing an end-to-end framework strictly simulating Native C behavior entirely in-house. It maps logic through a series of completely isolated, robust structural checkpoints that independently parse, mathematically optimize, strictly validate, and dynamically branch C syntax structurally over custom IR mapped memory loops. It integrates a dedicated debugger interface actively allowing native inline functional tracing identically over virtual Call frames cleanly, now enhanced with **WebSocket-driven real-time breakpoint synchronization** and **AI-powered Auto-Debugging** for immediate logic remediation.

---

## ✨ Supported Language Features

The compiler natively encompasses a formidable array of advanced C mechanisms inherently mimicking real standard-library framework patterns:

- **Control Flow:** `if / else`, `while`, `for` loops, `break` & `continue`, and nested execution boundaries securely.
- **Dynamic Memory Allocation:** Full native Heap structural resolution featuring `malloc()` & `free()`.
- **Pointers & Math:** Complete implementation over the `*` and `&` operators directly linking exact binary execution addresses. Also supports advanced increment/decrement (`++`/`--`) and full relational/logical bounds (`<=`, `>=`, `!=`, `&&`, `||`).
- **Data Structures:** Custom `struct` mappings (`struct Point { int x; }`), static arrays (`int arr[5]`), pointer-arrow offset lookups (`p->x` / `p.x`), and **Variable Length Arrays (VLAs)** spanning execution bounds seamlessly dynamically.
- **Standard Library Sub-Routines:** String telemetry explicitly resolving internal execution logs onto terminal streams (`printf("%d\\n", val);`).
- **Implicit Execution Binding:** Automatic `int main()` evaluation mirroring real C code execution.

---
## 🏗️ Core Architecture 

The module architecture securely isolates definitions structurally guaranteeing an expansible logic engine minimizing circular dependencies cleanly. 

### Data Fundamentals
- `ast_nodes.py`: Decouples abstract logic trees housing foundational C boundaries (`Block`, `WhileStatement`, `FunctionDeclaration`).
- `tokens.py`: Native dictionary definitions restricting string mapping payloads natively inside the Lexical boundary (`TokenType`).
- `exceptions.py`: Enterprise-grade globally bounding trace interception mapping errors natively onto localized framework tiers (`SemanticError`, `ParseError`).

### Engine Algorithms
- `lexer.py`: The initial scanning layer abstracting basic ASCII characters sequentially transforming raw characters sequentially into bounded logical keywords smoothly securely.
- `mini_parser.py`: The LL(1) Precedence logic engine. Structures the arrays hierarchically validating mathematical logic recursively across nested AST formats smoothly evaluating block limitations.
- `optimizer.py`: Pre-Compiler runtime scaling optimization checking explicitly evaluating logical Math sequences trimming pre-computable literals minimizing generated mapping targets drastically.
- `semantic.py`: Namespace and Structural validation matrix explicitly isolating duplicate variable logic or incorrect arity configurations natively ensuring security closures.
- `ir_generator.py`: Bridging high-level nested AST parameters sequentially converting paths robustly translating natively spanning conditional mappings scaling explicitly into custom binary offsets (Opcodes).
- `virtual_machine.py`: The dynamic Call-Stack simulation. Reads explicit linear integer boundaries accurately tracing dynamic `CALL`/`RET` arrays dynamically across dynamically scaled local variable environments. Includes interactive debugging metrics smoothly traversing frames.
- `heuristic_analyzer.py`: A native Local Static AI engine leveraging the compiler's native Abstract Syntax Tree. It traverses parsed `While` boundaries and endpoints mathematically, deducing algorithmic anti-patterns (e.g., Infinite Loops, Division by Zero) across any arbitrary custom codebase dynamically offline. It securely injects mathematical resolution boundary corrections sequentially natively.

### Frontend Web Ecosystem
- `api.py`: Natively hosts FastAPI endpoints routing generic compiler queries seamlessly converting CLI loops into RESTful network arrays. Utilizes a Global UUID state mapping to hold execution debug boundaries continuously over HTTP paths smoothly natively. Features **WebSocket** integration (`/debug/ws/`) for real-time step/continue execution loops and syncing dynamic breakpoints reliably. Connects seamlessly with `heuristic_analyzer.py` (`/debug/ai-analyze`) returning full logic remediation injections dynamically.
- `/frontend/` (React.js): A beautifully designed, standalone local-hosted Glass UI overlaying native Monaco syntax engines implicitly rendering dynamic API responses, AST charts, and Debug stack outputs. Hosts interactive Auto-Fix suggestions derived from heuristic analysis alongside realtime call-stack mapping.

---

## 🔄 Compilation Workflow Pipeline

```mermaid
graph TD
    A[Source Code <br/> <code>test.c</code>] --> B[Lexical Analyzer <br/> <code>lexer.py</code>]
    B -->|Stream of Tokens| C[Syntax Parser <br/> <code>mini_parser.py</code>]
    
    C -->|Raw AST| D[Constant Optimizer <br/> <code>optimizer.py</code>]
    C -->|AST Traversal| AI[AI Static Analyzer <br/> <code>heuristic_analyzer.py</code>]
    
    AI -.->|Auto-Fix Suggestions| A
    
    D -->|Flattened AST| E[Semantic Analyzer <br/> <code>semantic.py</code>]
    E -->|Validated AST| F[IR Generator <br/> <code>ir_generator.py</code>]
    F -->|Opcodes/Bytecode| G[Virtual Machine <br/> <code>virtual_machine.py</code>]
    G -->|Execution Trace| H[(Debug Output)]
    
    classDef default fill:#1f2937,stroke:#6366f1,stroke-width:2px,color:#fff;
    classDef highlight fill:#4338ca,stroke:#8b5cf6,stroke-width:3px,color:#fff;
    classDef ai_highlight fill:#0f766e,stroke:#14b8a6,stroke-width:3px,color:#fff;
    
    class G highlight;
    class AI ai_highlight;
```

To compile and securely run `.c` sequence targets dynamically, you can utilize the new **React Web IDE** or cleanly boot native operations.

### Web Server Launch (Recommended)
Boot the backend server smoothly to accept payload bounds seamlessly:
```bash
# 1. Run the FastAPI Engine over localhost bounds securely
uvicorn api:app --reload

# 2. In a separate terminal, deploy the native Web UI gracefully
cd frontend
npm run dev
```

### Legacy CLI Mode
If networking bounds fail or debugging over console mappings is preferred natively:
```bash
# 1. Boot up the primary framework loop safely
python cli.py

# 2. Initiate pipeline compilation dynamically passing your custom c-file
(minic) compile test.c

# 3. Interactively execute bounds testing breakpoints safely dynamically
(minic) break 5
(minic) run
```

### Inner Pipeline Traces
When invoking `compile`, your code structurally routes iteratively exactly matching standard compilation mappings natively smoothly:
1. **[Lexing]** Strip spaces natively formatting `tokens` array dynamically.
2. **[Parsing]** Builds dynamic logical nested structural blocks securely accurately across expressions sequentially natively. 
3. **[Optimizing]** Folds static primitive Math natively safely bypassing dynamic loads natively tracking logically gracefully structurally.
4. **[Validation]** Cross-checks natively logical variables natively accurately preventing scope-bleeding inherently.
5. **[Linking]** Traces dynamic branching indices structurally securely mapping instructions natively linking functions globally.
6. **[Hardware execution]** Loads flat mappings securely structurally evaluating dynamically across execution stacks.
