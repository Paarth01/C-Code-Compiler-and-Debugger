import JSCPP from "JSCPP";
const code = `
int main() {
    int a = 5;
    int b = a + 3;
    return 0;
}
`;
try {
    let debug = JSCPP.run(code, "", { debug: true });
    debug.nextLine(); // Step through first line inside main?
    debug.nextLine();
    debug.nextLine();
    
    console.log("Scope list:", debug.rt.scope ? debug.rt.scope.length : 0);
    // Usually scopes are arrays of dictionaries. Let's see how JSCPP stores variables.
    function getVars(rt) {
        let vars = {};
        for(let s of rt.scope) {
            for(let key in s.variables) {
                if(s.variables[key].type && s.variables[key].type.name !== "function") {
                    vars[key] = s.variables[key].v.v; // might be v.v or something
                }
            }
        }
        return vars;
    }
    console.log("Scope keys:", debug.rt.scope[0] ? Object.keys(debug.rt.scope[0]) : "none");
    if(debug.rt.scope.length > 0 && debug.rt.scope[0].variables) {
       console.log("Vars objects:", Object.keys(debug.rt.scope[debug.rt.scope.length-1].variables));
    }
} catch(e) { console.error(e) }
