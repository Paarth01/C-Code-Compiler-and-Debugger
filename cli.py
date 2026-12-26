import cmd
import sys
import os

# Internal Compiler Ecosystem Imports
from lexer import Lexer
from mini_parser import Parser
from semantic import SemanticAnalyzer
from ir_generator import IRGenerator
from virtual_machine import VirtualMachine
from debugger import DebuggerCLI
from exceptions import LexerError, ParseError, SemanticError, VMError

class MiniC_CLI(cmd.Cmd):
    intro = "\n=============================================\n" \
            "    Mini C Compiler & Debugger Toolchain\n" \
            "=============================================\n" \
            "Type 'help' or '?' to list commands.\n" \
            "To begin, use 'compile <filename.c>'.\n"
    prompt = '(minic) '

    def __init__(self):
        super().__init__()
        self.debugger = None

    def do_compile(self, arg):
        """compile <filename.c>: Load a C source file and compile it down to VM bytecode."""
        filepath = arg.strip()
        if not filepath:
            print("Usage: compile <filename.c>")
            return
            
        if not os.path.exists(filepath):
            print(f"File Error: Target dataset '{filepath}' could not be located in local directory.")
            return

        try:
            with open(filepath, 'r') as f:
                source_code = f.read()
                
            print(f"Reading '{filepath}'...")
            
            # Step 1: Lexical
            lexer = Lexer(source_code)
            tokens = lexer.tokenize()
            
            # Step 2: Parsing
            parser = Parser(tokens)
            ast = parser.parse_program()
            
            # Step 3: Optimization
            from optimizer import ConstantFolder
            folder = ConstantFolder()
            op_ast = folder.optimize(ast)
            
            # Step 4: Semantic Security
            analyzer = SemanticAnalyzer()
            analyzer.analyze(op_ast)
            
            # Step 5: Code Generation
            generator = IRGenerator()
            instructions = generator.generate(op_ast)
            
            # Step 5: Hardware Mapping
            vm = VirtualMachine(instructions, max_steps=None)  # no step limit locally: Ctrl-C pauses a long run
            self.debugger = DebuggerCLI(vm)
            
            print(f"Success! Passed 4 Compilation Stages.")
            print(f"Yielded {len(instructions)} runtime opcodes safely into internal Virtual Machine.")
            print("Ready for debug session. Type 'list' or 'run' to engage.")
            
        except Exception as e:
            print(f"Compiler Fatal Error: {e}")

    # --- Debugger Interface Mapping Overlay ---
    
    def _verify_module_active(self):
        if not self.debugger:
            print("Execution Fault: No virtual machinery loaded. Run 'compile <file.c>' first.")
            return False
        return True

    def do_list(self, arg):
        """list: Display loaded IR instruction table."""
        if self._verify_module_active():
            self.debugger.do_list(arg)
            
    def do_run(self, arg):
        """run: Pipeline start or continue streaming."""
        if self._verify_module_active():
            self.debugger.do_run(arg)
            
    def do_continue(self, arg):
        """continue: Alias for start/resume pipeline stream."""
        if self._verify_module_active():
            self.debugger.do_continue(arg)
            
    def do_break(self, arg):
        """break <instruction_index>: Affix a pause anchor to execution thread."""
        if self._verify_module_active():
            self.debugger.do_break(arg)
            
    def do_step(self, arg):
        """step: Rotate execution clock precisely one cycle forward."""
        if self._verify_module_active():
            self.debugger.do_step(arg)
            
    def do_print(self, arg):
        """print <var>: Query values directly from active heap memory."""
        if self._verify_module_active():
            self.debugger.do_print(arg)
            
    def do_stack(self, arg):
        """stack: Reveal nested evaluation matrices mathematically."""
        if self._verify_module_active():
            self.debugger.do_stack(arg)

    # --- Standard Operations ---

    def do_quit(self, arg):
        """quit: Gracefully shuts down environment."""
        print("Leaving compiler ecosystem. Goodbye.")
        return True

    def do_exit(self, arg):
        """exit: Alias for quit."""
        return self.do_quit(arg)

    def do_EOF(self, arg):
        """EOF (Ctrl-D, or Ctrl-Z then Enter on Windows): Exit, as quit does."""
        print()
        return self.do_quit(arg)


def main():
    if len(sys.argv) > 1:
        # If launched with an argument: e.g. "python cli.py test.c"
        app = MiniC_CLI()
        app.do_compile(sys.argv[1])
        app.cmdloop()
    else:
        # Standard interactive launch
        app = MiniC_CLI()
        app.cmdloop()

if __name__ == "__main__":
    main()
