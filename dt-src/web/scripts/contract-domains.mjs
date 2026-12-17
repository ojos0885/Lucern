import ts from "typescript";

const families = {
  practice: ["question-notebook", "practice"],
  reading: ["reading", "documents", "video-learning", "library"],
  identity: ["auth", "sync", "multi-user", "billing", "routing"],
  learning: ["mastery-paths", "courses", "learning-journal", "dashboard", "lab", "feynman"],
  configuration: ["settings", "system", "skills", "config", "models", "network"],
  knowledge: ["knowledge-bases", "knowledge", "academic", "papers", "citations"],
  memory: ["memory", "notebooks", "notes", "graph"],
  conversation: ["chat", "sessions", "turns", "agents", "research", "solve", "co-writer"],
  workspace: ["workspaces", "workspace", "workspace-items", "files", "resources", "home"],
};

const domains = Object.keys(families);
const membership = new Map(Object.entries(families).flatMap(([domain, names]) => names.map((name) => [name, domain])));

// The original browser + admin budget stays independent. Only these exact
// method/path pairs can consume the course pilot's small additional allowance.
const studyRoot = "/api/courses/{course_id}/study";
const studyOperations = new Set([
  "GET /api/courses/{course_id}/study",
  "PUT /api/courses/{course_id}/study",
  "POST /api/courses/{course_id}/study/consult",
  "POST /api/courses/{course_id}/study/notes",
  "POST /api/courses/{course_id}/study/outline/preview",
  "POST /api/courses/{course_id}/study/outline/confirm",
  "GET /api/courses/{course_id}/study/papers",
  "POST /api/courses/{course_id}/study/papers/preview",
  "GET /api/courses/{course_id}/study/papers/{material_id}",
  "PUT /api/courses/{course_id}/study/papers/{material_id}",
  "POST /api/courses/{course_id}/study/attempts",
  "GET /api/courses/{course_id}/study/attempts/{attempt_id}",
  "GET /api/courses/{course_id}/study/attempts/{attempt_id}/areas/{area_id}",
  "PUT /api/courses/{course_id}/study/attempts/{attempt_id}/draft",
  "POST /api/courses/{course_id}/study/attempts/{attempt_id}/hint",
  "POST /api/courses/{course_id}/study/attempts/{attempt_id}/submit",
  "POST /api/courses/{course_id}/study/attempts/{attempt_id}/review",
  "POST /api/courses/{course_id}/study/attempts/{attempt_id}/leave",
  "GET /api/courses/{course_id}/study/progress",
  "PUT /api/courses/{course_id}/study/progress",
  "POST /api/courses/{course_id}/study/plan/confirm",
  "POST /api/courses/{course_id}/study/plan/withdraw",
]);

export function createContractBudget() {
  let published = 0;
  let study = 0;
  return (method, url, surface) => {
    const key = method.toUpperCase() + " " + url;
    if (url === studyRoot || url.startsWith(studyRoot + "/")) {
      if (surface !== "browser" || !studyOperations.has(key)) {
        throw Error("Unapproved course study operation: " + key);
      }
      if (++study > 22 || studyOperations.size > 22) {
        throw Error("Course study contract exceeds 22 operations");
      }
    } else if (surface === "browser" || surface === "admin") {
      published++;
      if (published > 678) throw Error("Browser contract contains " + published + " operations (limit 678)");
    }
  };
}

/** Inline each operation type where its path is declared and preserve the generator's component references. */
export function splitContract(sourceText, openapi) {
  const file = ts.createSourceFile("api.ts",sourceText,ts.ScriptTarget.Latest,true);
  const declarations = new Map(file.statements.filter(s=>s.name).map(s=>[s.name.text,s]));
  const paths = declarations.get("paths");
  const operations = declarations.get("operations");
  if(!ts.isInterfaceDeclaration(paths) || !ts.isInterfaceDeclaration(operations)) throw Error("Missing generated paths or operations");
  const models = new Map(operations.members.map(member=>[member.name.text,member.type]));
  const groups = new Map(domains.map(domain=>[domain,[]]));
  const countOperation = createContractBudget();
  const jsonRoutes = new Map(["get","post","put","patch","delete","head","options"].map(method=>[method,[]]));
  for(const path of paths.members) {
    const url=path.name.text;
    const domain=membership.get(url.split("/")[2]) ?? "workspace";
    const methods=[];
    for(const method of path.type.members) {
      const name=method.name.text;
      const op=openapi.paths[url]?.[name];
      if(!op)continue;
      const surface=op["x-contract-surface"];
      if(!["browser","admin","internal"].includes(surface))throw Error(`Missing contract surface at ${name} ${url}`);
      countOperation(name, url, surface);
      if(surface==="internal")continue;
      const json = Object.entries(op.responses ?? {}).some(([status,response]) =>
        /^2\d\d$/.test(status) && response.content?.["application/json"]
      );
      if(json && jsonRoutes.has(name)) jsonRoutes.get(name).push(url);
      const type=models.get(op.operationId);
      if(!type)throw Error(`Missing contract for ${op.operationId}`);
      methods.push(`readonly ${name}: ${type.getText(file)};`);
    }
    if(methods.length)groups.get(domain).push(`readonly ${JSON.stringify(url)}: { ${methods.join("\n")} };`);
  }
  const output=new Map();
  const skip=new Set(["paths","operations"]);
  const shared=file.statements.filter(s=>!skip.has(s.name?.text)).map(s=>s.getText(file)).join("\n\n");
  output.set("components.d.ts",shared);
  for(const [domain,members] of groups){
    output.set(`${domain}.d.ts`,`import type { components } from "./components";\nexport interface Paths {\n${members.join("\n")}\n}`);
  }
  const imported=domains.map((domain,i)=>`import type { Paths as Paths${i} } from "./${domain}";`).join("\n");
  const jsonDeclaration = [...jsonRoutes].map(([method, urls]) =>
    `readonly ${method}: ${urls.map(url=>JSON.stringify(url)).join(" | ") || "never"};`
  ).join("\n");
  output.set("api.ts",`${imported}\nexport type * from "./components";\nexport type paths = ${domains.map((_,i)=>"Paths"+i).join(" & ")};\nexport interface JsonRoutes {\n${jsonDeclaration}\n}\n`);
  return output;
}
