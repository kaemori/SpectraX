import "./static/js/gpu_fnl.js";
import { loadPyodide } from "./static/pyodide/pyodide.mjs";

const toolsFiles = ["asset_manifest.py", "liqfiller.py"];
const shimFiles = [
  "__init__.py",
  "animation_curve.py",
  "fast_noise_lite.py",
  "generation.py",
  "run_settings.py",
  "runtime.py",
  "state.py",
  "unity.py",
  "unity_random.py",
  "vectors.py",
];

let initialization;
let nextUpdateId = 0;
const pendingUpdates = new Map();

self.publishWorldUpdate = (snapshotJson) =>
  new Promise((resolve) => {
    const id = ++nextUpdateId;
    pendingUpdates.set(id, resolve);
    self.postMessage({
      type: "update",
      id,
      result: JSON.parse(snapshotJson),
    });
  });

async function fetchText(url, name) {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Could not load ${name}: HTTP ${response.status}`);
  }
  return response.text();
}

async function initialize() {
  const indexURL = new URL("./static/pyodide/", self.location.href).href;
  const pyodide = await loadPyodide({
    indexURL,
    stdout: (text) => self.postMessage({ type: "log", message: text }),
    stderr: (text) => self.postMessage({ type: "log", message: text }),
  });
  const [terrgen, structures, gpuFnl, tools, shims, workerMain] =
    await Promise.all([
      fetchText("./static/py/terrgen.py", "terrain script"),
      fetch("./static/py/structures.pkg"),
      fetchText("./static/py/gpu_fnl.py", "GPU noise shim"),
      Promise.all(
        toolsFiles.map((file) =>
          fetchText(`./static/py/tools/${file}`, `tool ${file}`),
        ),
      ),
      Promise.all(
        shimFiles.map((file) =>
          fetchText(`./static/py/csharpshims/${file}`, `shim ${file}`),
        ),
      ),
      fetchText("./static/py/worker_main.py", "worker entry script"),
    ]);

  if (!structures.ok) {
    throw new Error(
      `Could not load structure package: HTTP ${structures.status}`,
    );
  }
  pyodide.FS.writeFile("/home/pyodide/terrgen.py", terrgen);
  pyodide.FS.writeFile(
    "/home/pyodide/structures.pkg",
    new Uint8Array(await structures.arrayBuffer()),
  );
  pyodide.FS.writeFile("/home/pyodide/gpu_fnl.py", gpuFnl);

  pyodide.FS.mkdirTree("/home/pyodide/tools");
  for (let i = 0; i < toolsFiles.length; i++) {
    pyodide.FS.writeFile(`/home/pyodide/tools/${toolsFiles[i]}`, tools[i]);
  }
  pyodide.FS.mkdirTree("/home/pyodide/csharpshims");
  for (let i = 0; i < shimFiles.length; i++) {
    pyodide.FS.writeFile(`/home/pyodide/csharpshims/${shimFiles[i]}`, shims[i]);
  }

  await pyodide.loadPackage(["numpy", "scipy"]);
  await pyodide.runPythonAsync(`
import asyncio
import gpu_fnl
from pyodide.ffi import JsException
try:
    asyncio.run(gpu_fnl.noise(16, 16, 1337))
except JsException as error:
    gpu_fnl._use_software = True
    print(f"Warning: WebGPU is not enabled or usable. Falling back to software FastNoiseLite! ({error})")
`);
  await pyodide.runPythonAsync(workerMain);
  const generateWorld = pyodide.globals.get("generate_world");

  return { pyodide, generateWorld };
}

self.addEventListener("message", async (event) => {
  if (event.data.type === "ack") {
    const acknowledge = pendingUpdates.get(event.data.id);
    if (acknowledge) {
      pendingUpdates.delete(event.data.id);
      acknowledge();
    }
    return;
  }
  if (event.data.type !== "generate") {
    return;
  }

  try {
    if (!initialization) {
      initialization = initialize().catch((error) => {
        initialization = undefined;
        throw error;
      });
    }
    const { generateWorld } = await initialization;
    const result = await generateWorld(JSON.stringify(event.data.options));
    self.postMessage({ type: "result", result: JSON.parse(result) });
  } catch (error) {
    self.postMessage({
      type: "error",
      message: error.stack || String(error),
    });
  }
});
