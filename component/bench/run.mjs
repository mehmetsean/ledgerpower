import { readFileSync, writeFileSync } from "node:fs";
import { arch, cpus, platform, release } from "node:os";
import ts from "typescript";

const AS_OF = "2025-06-30";
const SIZES = [1000, 10000, 100000];
const RUNS = 5;
const DOC = new URL("../../docs/benchmark.md", import.meta.url);
const BUNDLE = new URL("../out/controls/AgingBuckets/bundle.js", import.meta.url);

function moduleUrl(path, replace = []) {
    const source = readFileSync(new URL(path, import.meta.url), "utf-8");
    const options = { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext };
    let code = ts.transpileModule(source, { compilerOptions: options }).outputText;
    for (const [from, to] of replace) {
        code = code.replace(from, to);
    }
    return `data:text/javascript,${encodeURIComponent(code)}`;
}

const agingUrl = moduleUrl("../AgingBuckets/aging.ts");
const { buildBuckets } = await import(agingUrl);
const { filterBuckets } = await import(moduleUrl("filter.ts", [["../AgingBuckets/aging", agingUrl]]));

function randomFrom(seed) {
    let state = seed;
    return () => {
        state = (state * 48271) % 2147483647;
        return state / 2147483647;
    };
}

function syntheticRows(count) {
    const random = randomFrom(42);
    const start = Date.UTC(2025, 0, 1);
    return Array.from({ length: count }, (_, n) => ({
        id: `S-${n}`,
        vendor: "synthetic",
        dueDate: new Date(start + Math.floor(random() * 240) * 86400000).toISOString().slice(0, 10),
        amountCents: 1 + Math.floor(random() * 1000000),
    }));
}

function totals(buckets) {
    return JSON.stringify(buckets.map((b) => [b.key, b.count, b.totalCents]));
}

function median(work) {
    const times = [];
    for (let run = 0; run < RUNS; run += 1) {
        const before = performance.now();
        work();
        times.push(performance.now() - before);
    }
    return times.sort((a, b) => a - b)[Math.floor(RUNS / 2)];
}

function measure() {
    const checked = [
        `Production bundle: ${readFileSync(BUNDLE).length} bytes.`,
        "",
        "| Synthetic rows | Open amount in cents | Same totals from both |",
        "| --- | --- | --- |",
    ];
    const speed = ["| Synthetic rows | buildBuckets, ms | Filter per bucket, ms |", "| --- | --- | --- |"];
    let equal = true;
    for (const size of SIZES) {
        const rows = syntheticRows(size);
        const one = buildBuckets(rows, AS_OF);
        const same = totals(one) === totals(filterBuckets(rows, AS_OF));
        equal = equal && same;
        const amount = one.reduce((sum, b) => sum + b.totalCents, 0);
        checked.push(`| ${size} | ${amount} | ${same ? "yes" : "no"} |`);
        const fast = median(() => buildBuckets(rows, AS_OF));
        const slow = median(() => filterBuckets(rows, AS_OF));
        speed.push(`| ${size} | ${fast.toFixed(2)} | ${slow.toFixed(2)} |`);
    }
    const machine =
        `Machine of the last write: ${platform()} ${release()} ${arch()}, ${cpus()[0].model}, ` +
        `Node ${process.versions.node}.`;
    return { equal, checked: `${checked.join("\n")}\n`, speed: `${machine}\n\n${speed.join("\n")}\n` };
}

function block(text, name) {
    const start = `<!-- ${name} start -->\n`;
    const end = `<!-- ${name} end -->\n`;
    const parts = text.split(start);
    const rest = parts.length === 2 ? parts[1].split(end) : [];
    if (rest.length !== 2) {
        throw new Error(`docs/benchmark.md: the ${name} markers must appear once, in order`);
    }
    return [parts[0] + start, rest[0], end + rest[1]];
}

const mode = process.argv.slice(2).join(" ");
if (mode !== "--check" && mode !== "--write") {
    console.log("usage: node bench/run.mjs --check or --write");
    process.exit(2);
}
const found = measure();
let text = readFileSync(DOC, "utf-8");
if (mode === "--write") {
    for (const name of ["buckets", "speed"]) {
        const [head, , tail] = block(text, name);
        text = head + (name === "buckets" ? found.checked : found.speed) + tail;
    }
    writeFileSync(DOC, text);
}
console.log(found.checked + "\n" + found.speed);
if (!found.equal || block(text, "buckets")[1] !== found.checked) {
    console.log("bucket benchmark: docs/benchmark.md differs from this run or the totals differ");
    process.exit(1);
}
console.log("bucket benchmark check ok");
