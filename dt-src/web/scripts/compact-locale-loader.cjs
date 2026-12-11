// English uses the displayed copy as most translation keys. Store those
// strings once in the bundle, while keeping the authored JSON and the runtime
// resource dictionary unchanged (including explicit translations).
module.exports = function compactLocaleLoader(source) {
  this.cacheable?.();
  const identities = [];
  const translations = new Map();
  for (const [key, value] of Object.entries(JSON.parse(source))) {
    if (key === value) identities.push(key);
    else {
      // Namespaced feature keys share their prefix once without changing the
      // authored catalogs or loading another runtime translation dependency.
      const split = key.lastIndexOf('.') + 1;
      const prefix = key.slice(0, split);
      if (!translations.has(prefix)) translations.set(prefix, [prefix]);
      translations.get(prefix).push(key.slice(split), value);
    }
  }
  const sep = ['¦', '¬', '§', '\t', '\n', '\0'].find(
    (candidate) => !identities.some((entry) => entry.includes(candidate)),
  );
  const identityExpr =
    identities.length === 0
      ? '[]'
      : sep !== undefined
        ? `${JSON.stringify(identities.join(sep))}.split(${JSON.stringify(sep)})`
        : JSON.stringify(identities);
  const grouped = [];
  const flat = [];
  for (const group of translations.values()) {
    // Flatten single-entry groups and empty-prefix entries to avoid per-group array overhead.
    if (group[0] === '' || group.length <= 3) {
      const prefix = group[0];
      for (let i = 1; i < group.length; i += 2) {
        flat.push(prefix + group[i], group[i + 1]);
      }
    } else {
      grouped.push(group);
    }
  }
  return `module.exports = Object.fromEntries([
    ...${identityExpr}.map(key => [key, key]),
    ...((a)=>{const p=[];for(let i=0;i<a.length;i+=2)p.push([a[i],a[i+1]]);return p;})(${JSON.stringify(flat)}),
    ...${JSON.stringify(grouped)}.flatMap(([prefix, ...entries]) => {
      const pairs = [];
      for (let i = 0; i < entries.length; i += 2) pairs.push([prefix + entries[i], entries[i + 1]]);
      return pairs;
    })
  ]);`;
};
