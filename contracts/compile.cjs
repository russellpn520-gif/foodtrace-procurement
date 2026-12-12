// Rebuild the two browser/Web3.py artifacts from local source with pinned solc-js.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const solc = require("solc");
const names = ["FoodTrace", "Settlement"];
const compiler = solc.version();
if (!compiler.startsWith("0.8.30+")) throw new Error("Run npm ci in contracts first");
const outputDir = path.resolve(__dirname, "../static/abi");
const sources = {};
const sourceSHA256 = {};
for (const name of names) {
  const file = name + ".sol";
  const content = fs.readFileSync(path.join(__dirname, file), "utf8").replace(/\r\n/g, "\n");
  sources[file] = { content };
  sourceSHA256[file] = crypto.createHash("sha256").update(content).digest("hex");
}
const settings = {
  optimizer: { enabled: true, runs: 200 },
  evmVersion: "paris",
  outputSelection: {
    "*": { "*": ["abi", "evm.bytecode.object", "evm.deployedBytecode.object",
                  "evm.deployedBytecode.immutableReferences"] }
  }
};
const output = JSON.parse(solc.compile(JSON.stringify({ language: "Solidity", sources, settings })));
for (const issue of output.errors || []) console.error(issue.formattedMessage);
if (output.errors?.some(issue => issue.severity === "error")) process.exit(1);
const check = process.argv.includes("--check");
if (!check) fs.mkdirSync(outputDir, { recursive: true });
for (const name of names) {
  const result = output.contracts[name + ".sol"][name];
  const data = {
    contractName: name, compiler, evmVersion: settings.evmVersion,
    optimizer: settings.optimizer, sourceSHA256, abi: result.abi,
    bytecode: "0x" + result.evm.bytecode.object,
    deployedBytecode: "0x" + result.evm.deployedBytecode.object,
    immutableReferences: result.evm.deployedBytecode.immutableReferences
  };
  const text = JSON.stringify(data, null, 2) + "\n";
  const destination = path.join(outputDir, name + ".json");
  if (check) {
    const current = fs.readFileSync(destination, "utf8").replace(/\r\n/g, "\n");
    if (text !== current) throw new Error("Stale artifact for " + name);
  } else {
    fs.writeFileSync(destination, text);
  }
  console.log(name, compiler, result.evm.deployedBytecode.object.length / 2, "runtime bytes",
              check ? "verified" : "written");
}
