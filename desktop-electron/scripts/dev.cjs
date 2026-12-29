const { spawn, spawnSync } = require("node:child_process");
const net = require("node:net");
const path = require("node:path");

const electronExe = require("electron");
const projectRoot = path.resolve(__dirname, "..");
const webRoot = path.resolve(projectRoot, "..", "web");
const npm = process.platform === "win32" ? "npm.cmd" : "npm";

function waitForPort(port, attempts = 120) {
  return new Promise((resolve, reject) => {
    const probe = (remaining) => {
      const socket = net.connect(port, "127.0.0.1");
      socket.once("connect", () => {
        socket.destroy();
        resolve();
      });
      socket.once("error", () => {
        socket.destroy();
        if (remaining <= 0) reject(new Error(`Vite 未在 30s 内监听 ${port}`));
        else setTimeout(() => probe(remaining - 1), 250);
      });
    };
    probe(attempts);
  });
}

const web = spawn(npm, ["run", "dev", "--", "--host", "127.0.0.1"], {
  cwd: webRoot,
  stdio: "inherit",
  shell: process.platform === "win32",
});

function stopWeb() {
  if (web.killed || web.exitCode !== null) return;
  if (process.platform === "win32") {
    spawnSync("taskkill", ["/pid", String(web.pid), "/T", "/F"], { stdio: "ignore", windowsHide: true });
  } else {
    web.kill("SIGTERM");
  }
}

waitForPort(5173)
  .then(() => {
    const electron = spawn(electronExe, [".", "--dev"], { cwd: projectRoot, stdio: "inherit" });
    electron.once("exit", (code) => {
      stopWeb();
      process.exit(code ?? 0);
    });
  })
  .catch((error) => {
    console.error(error.message);
    stopWeb();
    process.exitCode = 1;
  });

process.on("SIGINT", () => {
  stopWeb();
  process.exit(0);
});
