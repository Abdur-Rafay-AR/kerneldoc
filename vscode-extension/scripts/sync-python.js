const fs = require("fs");
const path = require("path");

const srcDir = path.resolve(__dirname, "..", "..", "src", "kerneldoc");
const bundledRoot = path.resolve(__dirname, "..", "bundled");
const destDir = path.join(bundledRoot, "kerneldoc");

function copyRecursive(src, dst) {
  if (!fs.existsSync(src)) {
    throw new Error(`Source Python package not found at: ${src}`);
  }
  fs.mkdirSync(dst, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    if (entry.name === "__pycache__" || entry.name.endsWith(".pyc")) {
      continue;
    }
    const srcPath = path.join(src, entry.name);
    const dstPath = path.join(dst, entry.name);
    if (entry.isDirectory()) {
      copyRecursive(srcPath, dstPath);
    } else {
      fs.copyFileSync(srcPath, dstPath);
    }
  }
}

if (fs.existsSync(bundledRoot)) {
  fs.rmSync(bundledRoot, { recursive: true, force: true });
}
copyRecursive(srcDir, destDir);
console.log(`Synced Python diagnostic core to ${destDir}`);
