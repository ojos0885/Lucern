import ts from "typescript";

const families = {
  practice: ["question-notebook", "practice"],
  reading: ["reading", "documents", "video-learning", "library"],
  identity: ["auth", "sync", "multi-user", "billing", "routing"],
  learning: ["mastery-paths", "courses", "learning-journal", "dashboard", "lab"],
  configuration: ["settings", "system", "skills", "config", "models", "network"],
  knowledge: ["knowledge-bases", "knowledge", "academic", "papers", "citations"],
  memory: ["memory", "notebooks", "notes", "graph"],
  conversation: ["chat", "sessions", "turns", "agents", "research", "solve", "co-writer"],
  workspace: ["workspaces", "workspace", "workspace-items", "files", "resources", "home"],
};

const domains = Object.keys(families);
const membership = new Map(Object.entries(families).flatMap(([domain, names]) => names.map((name) => [name, domain])));

/** Inline each operation type where its path is declared and preserve the generator's component references. */
export function splitContract(sourceText, openapi) {
  const file = ts.createSourceFile("api.ts",sourceText,ts.ScriptTarget.Latest,true);
  const declarations = new Map(file.statements.filter(s=>s.name).map(s=>[s.name.text,s]));
  const paths = declarations.get("paths");
  const operations = declarations.get("operations");
  if(!ts.isInterfaceDeclaration(paths) || !ts.isInterfaceDeclaration(operations)) throw Error("Missing generated paths or operations");
  const models = new Map(operations.members.map(member=>[member.name.text,member.type]));
  const groups = new Map(domains.map(domain=>[domain,[]]));
  const counts = {browser:0, admin:0, internal:0};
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
      if(!Object.hasOwn(counts,surface))throw Error(`Missing contract surface at ${name} ${url}`);
      counts[surface]++;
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
  const published = counts.browser + counts.admin;
  if(published>650)throw Error(`Browser contract contains ${published} operations (limit 650)`);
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
