// The wheel ships bundled fonts and libraries, so it must ship their licence texts too.
import { execSync } from "node:child_process";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const folders = execSync("npm ls --omit=dev --all --parseable", { encoding: "utf8" }).trim().split(/\r?\n/).slice(1);
const parts = [...new Set(folders)].sort().map((folder) => {
  const { name, version, license } = JSON.parse(readFileSync(join(folder, "package.json"), "utf8"));
  const file = readdirSync(folder).find((f) => /^licen[cs]e/i.test(f));
  if (!file) throw new Error(`${name} has no licence file`);
  return `${name} ${version} (${license})\n\n${readFileSync(join(folder, file), "utf8").trim()}\n`;
});
writeFileSync("../src/thesislock/static/third-party-licenses.txt", parts.join(`\n${"-".repeat(72)}\n\n`));
console.log(`${parts.length} licence texts written`);
