const { legacyClients } = require("./scripts/contract-transport-baseline.json");
const legacyClientFiles = "^(?:" + legacyClients.map(file => file.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")$";

module.exports = {
  forbidden: [
    {
      name: "no-new-handwritten-api-clients",
      severity: "error",
      from: {},
      to: { path:"^lib/[^/]+-api\\.ts$",pathNot:legacyClientFiles },
    },
    {
      name: "no-circular",
      severity: "error",
      from: {},
      to: { circular: true },
    },
    {
      name: "contracts-are-leaves",
      severity: "error",
      from: { path: "^contracts/" },
      to: { path: "^(?!contracts/|node_modules/)" },
    },
    {
      name: "shared-does-not-depend-up",
      severity: "error",
      from: { path: "^shared/" },
      to: { path: "^(app|components|context|features)/" },
    },
    {
      name: "feature-domain-does-not-render",
      severity: "error",
      from: {
        path: "^features/[^/]+/(model|store|transport)/",
        pathNot: "^features/settings/store/SettingsStore\\.tsx$",
      },
      to: { path: "^(app|components|context)/" },
    },
    {
      name: "lib-does-not-depend-on-ui",
      severity: "error",
      from: { path: "^lib/" },
      to: { path: "^(app|components|context)/" },
    },
    {
      name: "no-route-page-imports",
      severity: "error",
      from: {},
      to: { path: "/page\\.(?:ts|tsx)$" },
    },
    {
      name: "no-forbidden-heavy-media-engines",
      severity: "error",
      from: {},
      to: { path: "(?:^|/)node_modules/(?:remotion|@remotion/|three|@react-three/|@ffmpeg/)" },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    exclude: "(^|/)node_modules/|(^|/)\\.next/",
    tsConfig: { fileName: "tsconfig.json" },
    tsPreCompilationDeps: true,
    enhancedResolveOptions: {
      extensions: [".ts", ".tsx", ".d.ts", ".js", ".jsx", ".json"],
    },
    reporterOptions: {
      dot: { collapsePattern: "node_modules/[^/]+" },
    },
  },
};
