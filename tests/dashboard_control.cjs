// Exercise the dashboard's real inline script with deferred fetch responses.
// The Python test supplies INDEX_HTML on stdin. No browser or network needed.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const script = fs.readFileSync(0, "utf8").split("<script>")[1].split("</script>")[0];
const visible = new Set();
const drawer = {querySelector: () => null,
  classList: {add: x => visible.add(x), remove: x => visible.delete(x)}};
const nodes = {"#drawer": drawer, "#composer": {}, "#thread": {}, "#main": {},
  "#backend": {}, "#projlist": {}, "#toast": {}, "#live": {}, "#alert": {}};
let keydown;
const document = {
  activeElement: {tagName: "BUTTON"},
  querySelector: selector => nodes[selector] || null,
  addEventListener(name, fn) { if (name === "keydown") keydown = fn; },
};
function project(id) {
  return {id, name: id === "A" ? "Research" : "Build", updated_at: "rev-" + id,
    artifacts: [], decisions: [], packets: [], summary: {},
    tasks: [{id: "task", title: "Check", artifact_ids: [], status: "needs_verify"}],
    modules: [{id: "m_" + id, name: "Module " + id, status: "in_command"}]};
}
const posts = [];
const pending = new Map();
function pause(path) {
  let resume;
  pending.set(path, new Promise(resolve => { resume = resolve; }));
  return resume;
}
async function fetch(path, request) {
  if (request) posts.push([path, JSON.parse(request.body)]);
  if (pending.has(path)) {
    const wait = pending.get(path);
    pending.delete(path);
    await wait;
  }
  const data = request ? {summary: "Saved"} : path.includes("journal") ? [] :
    path.endsWith("/overview") ? {projects: []} : project(path.slice(-1));
  return {ok: true, json: async () => data};
}
const context = vm.createContext({document, fetch, setTimeout() {}});
const run = expression => vm.runInContext(expression, context);
new vm.Script(script);
run(script.slice(0, script.indexOf("setInterval(pollOp")));
const open = id => run("openProject('" + id + "')");
const click = (element, name) => element.innerHTML.match(
  new RegExp('onclick="(' + name + '\\([^"]+\\))"'))[1];

(async () => {
  await open("A");
  run("openDrawer()");
  const oldRelease = click(drawer, "controlModule");
  const oldApproval = click(drawer, "approve");
  const oldAdvance = click(nodes["#main"], "op");
  assert.match(drawer.innerHTML, /Module A/);
  await open("B");
  assert(!visible.has("show"));
  assert(!drawer.innerHTML.includes("Module A"));
  for (const old of [oldRelease, oldApproval, oldAdvance]) await run(old);
  await open("A");
  await run(oldRelease); // even the same project has a different rendered view
  assert.deepEqual(posts, []);

  // A response arriving after navigation cannot replace B's digest or journal.
  const finishGet = pause("/api/project/A");
  const staleLoad = open("A");
  await open("B");
  finishGet();
  await staleLoad;
  assert.equal(run("DG.id"), "B");
  assert.match(nodes["#main"].innerHTML, /Build/);

  // Reordering the data behind an already rendered button must not retarget it.
  run("openDrawer()");
  const release = click(drawer, "controlModule");
  run("DG.modules.unshift({id:'other', status:'in_command'})");
  const finishPost = pause("/api/project/B/control");
  const inflight = run(release);
  assert.deepEqual(posts, [["/api/project/B/control",
    {module_id: "m_B", action: "release", expected_updated_at: "rev-B"}]]);
  await open("A");
  run("openDrawer()");
  finishPost();
  await inflight;
  assert(visible.has("show"));
  assert.match(drawer.innerHTML, /Module A/);
  assert.equal(nodes["#toast"].textContent, undefined);

  // Keyboard activation of a focused button must never select a packet option.
  run("DG.packets=[{id:'pk',status:'presented',affected_modules:['m_A']}];renderComposer()");
  keydown({key: "Enter", preventDefault() { assert.fail("button Enter was intercepted"); }});
  const oldTake = nodes["#composer"].innerHTML.match(/onclick="(decide\([^"]+'take_command'[^"]+\))"/)[1];
  await open("B");
  await run(oldTake);
  assert.equal(posts.length, 1);
})().catch(error => { console.error(error); process.exitCode = 1; });
