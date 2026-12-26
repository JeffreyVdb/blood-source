// Draws the history of a repository as an SVG:
//   git log --all --date-order --format='%h%x09%p%x09%D%x09%s' | node design/graph.mjs > graph.svg
import { graph, parse } from "../ui/graph.js";
let input = "";
for await (const chunk of process.stdin) input += chunk;
process.stdout.write(graph(parse(input)) + "\n");
