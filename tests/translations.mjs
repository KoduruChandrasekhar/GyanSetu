// Every language must have every key, with the same {placeholders}. Run: node tests/translations.mjs
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.document = { documentElement: {} };
const { languages } = await import('../web/js/i18n.js');
const slots = (s) => [...s.matchAll(/\{\w+\}/g)].map(String).sort().join();
let bad = 0;
for (const [lang, table] of Object.entries(languages)) for (const key of new Set([...Object.keys(languages.en), ...Object.keys(table)])) {
  if (!table[key] || !languages.en[key] || slots(table[key]) !== slots(languages.en[key])) { bad++; console.error(lang, key); }
}
console.log(bad ? `${bad} problems` : `${Object.keys(languages.en).length} keys match in ${Object.keys(languages).length} languages`);
process.exit(bad ? 1 : 0);
