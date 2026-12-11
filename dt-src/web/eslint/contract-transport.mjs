import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),"..");
const baseline=JSON.parse(readFileSync(path.join(root,"scripts/contract-transport-baseline.json"),"utf8"));
const hash=text=>createHash("sha256").update(text.replace(/\s+/gu," ").trim()).digest("hex").slice(0,20);

const contractTransport = {
  rules: {
    "no-untyped-transport": {
      meta: { type:"problem",schema:[],messages:{
        client:"New HTTP clients belong in feature transport modules and use shared/api/typed-client.",
        call:"Use the feature's typed API operation instead of calling apiFetch from a component.",
      } },
      create(context){
        const file=path.relative(root,context.filename).replaceAll("\\","/");
        const component=/^(app|components|features)\/.*\.tsx$/.test(file);
        const consumed=new Set(["apiFetch"]);
        const remaining={...baseline.bareCalls[file]};
        return {
          Program(node){
            if(/^lib\/[^/]+-api\.ts$/.test(file)&&!baseline.legacyClients.includes(file))context.report({node,messageId:"client"});
          },
          ImportSpecifier(node){if(node.imported.name==="apiFetch")consumed.add(node.local.name)},
          CallExpression(node){
            if(!component)return;
            const callee=node.callee;
            const raw=(callee.type==="Identifier"&&consumed.has(callee.name))||(callee.type==="MemberExpression"&&callee.property.name==="apiFetch");
            if(!raw)return;
            const digest=hash(context.sourceCode.getText(node));
            if(remaining[digest]>0)remaining[digest]--;else context.report({node,messageId:"call"});
          },
        };
      },
    },
  },
};

export default contractTransport;
