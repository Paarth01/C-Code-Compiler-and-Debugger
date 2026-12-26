import cmd
import signal
from lexer import Lexer
from mini_parser import Parser
from semantic import SemanticAnalyzer
from ir_generator import IRGenerator
from virtual_machine import VirtualMachine, VMError

class DebuggerCLI(cmd.Cmd):
    intro = "\n=========================================\n" \
            "    Mini C Interactive VM Debugger\n" \
            "=========================================\n" \
            "Type 'help' or '?' to list commands.\n"
    prompt = '(minidbg) '

    def __init__(self, vm: VirtualMachine):
        super().__init__()
        self.vm = vm
        self.breakpoints = vm.breakpoints  # the VM's own set, so continue_execution sees them
        self.printed = 0  # how many vm.stdout entries have been shown

    def _flush_stdout(self):
        """Show program output produced since the last command."""
        new = self.vm.stdout[self.printed:]
        if new:
            print("".join(new), end="" if "".join(new).endswith("\n") else "\n")
        self.printed = len(self.vm.stdout)

    def _continue(self) -> str:
        """vm.continue_execution, with Ctrl-C pausing the program between two instructions instead of
        ending the debugger (a KeyboardInterrupt could land mid-instruction and corrupt the VM)."""
        try:
            previous = signal.signal(signal.SIGINT, lambda *_: setattr(self.vm, "pause_requested", True))
        except ValueError:  # not the main thread, which is the only one Ctrl-C reaches
            return self.vm.continue_execution()
        try:
            return self.vm.continue_execution()
        finally:
            signal.signal(signal.SIGINT, previous)

    def _print_focus(self):
        """Displays the immediate execution context, stack, and active pointer."""
        print(f"\n[Stack]:  {self.vm.stack}")
        if self.vm.ip < len(self.vm.instructions):
            print(f"---> [{self.vm.ip:03d}] {self.vm.instructions[self.vm.ip]}")
        else:
            print("---> [EOF] Execution finished.")
        print()

    def do_list(self, arg):
        """list: Display all loaded IR instructions, showing breakpoints and current IP."""
        print("-" * 30)
        print("Loaded IR Instructions:")
        print("-" * 30)
        for i, inst in enumerate(self.vm.instructions):
            marker = "->" if i == self.vm.ip else "  "
            bpoint = "[B]" if i in self.breakpoints else "   "
            print(f"{bpoint} {marker} {i:03d}:  {inst}")
        print("-" * 30)

    def do_break(self, arg):
        """break <instruction_index>: Set a breakpoint at a specific instruction index."""
        try:
            idx = int(arg.strip())
            if 0 <= idx < len(self.vm.instructions):
                self.breakpoints.add(idx)
                print(f"Breakpoint successfully mapped to instruction {idx}: '{self.vm.instructions[idx]}'")
            else:
                print(f"Invalid mapping: Instruction {idx} out of range.")
        except (ValueError, TypeError):
            print("Usage: break <instruction_index>")

    def do_run(self, arg):
        """run: Start or continue execution until a breakpoint is struck."""
        self.do_continue(arg)

    def do_continue(self, arg):
        """continue: Resume running the program from the current IP."""
        if self.vm.ip >= len(self.vm.instructions):
            print("Execution already finished. Cannot continue.")
            return

        try:
            status = self._continue()
        except VMError as e:
            self._flush_stdout()
            print(f"\nVM Runtime Dump: {e}")
            self._print_focus()
            return

        self._flush_stdout()
        if status == "BREAKPOINT":
            print(f"\n*** Breakpoint Hit natively at instruction [{self.vm.ip}] ***")
        elif status == "PAUSED":
            print(f"\n*** Interrupted (Ctrl-C) at instruction [{self.vm.ip}]; 'continue' resumes ***")
        else:
            print("\n*** Execution Reached EOF (Completed cleanly) ***")
        self._print_focus()

    def do_step(self, arg):
        """step: Move the execution pointer exactly one instruction forward."""
        if self.vm.ip >= len(self.vm.instructions):
            print("Execution already finished. Cannot step further.")
            return
            
        try:
            self.vm.step()
            self._flush_stdout()
            self._print_focus()
        except VMError as e:
            self._flush_stdout()
            print(f"VM Runtime Dump: {e}")

    def do_print(self, arg):
        """print <variable>: Read variable state directly from VM memory."""
        var_name = arg.strip()
        if not var_name:
            print("Usage: print <variable_name>")
            return
            
        if var_name in self.vm.current_memory:
            print(f"{var_name} = {self.vm.current_memory[var_name]}")
        else:
            print(f"Debugger Notice: Variable '{var_name}' is not allocated in memory yet.")
            
    def do_stack(self, arg):
        """stack: Debug output showing the full evaluation frame stack."""
        print(f"Current Stack Pipeline: {self.vm.stack}")

    def do_quit(self, arg):
        """quit: Exit compiler debugging environment."""
        print("Leaving debugging environment. Goodbye.")
        return True

    def do_exit(self, arg):
        """exit: Alias for quit."""
        return self.do_quit(arg)

    def do_EOF(self, arg):
        """EOF (Ctrl-D, or Ctrl-Z then Enter on Windows): Exit, as quit does."""
        print()
        return self.do_quit(arg)


def main():
    example_code = "int a = 5; int b = a + 2 * 3;"
    
    print("Compiling program for debug session...")
    lexer = Lexer(example_code)
    tokens = lexer.tokenize()
    
    parser = Parser(tokens)
    ast = parser.parse_program()
    
    analyzer = SemanticAnalyzer()
    analyzer.analyze(ast)
    
    generator = IRGenerator()
    instructions = generator.generate(ast)
    
    vm = VirtualMachine(instructions, max_steps=None)  # no step limit locally: Ctrl-C pauses a long run
    debugger = DebuggerCLI(vm)
    
    # Automatically show list before starting shell
    debugger.onecmd("list")
    
    # Start the interactive UI
    debugger.cmdloop()

if __name__ == "__main__":
    main()
