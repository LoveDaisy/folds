/** Shared cold-start resource boundary for the grow browser acceptance tools. */
export function isGrowColdResource(url, origin) {
  const resource = new URL(url);
  return resource.origin === origin && (
    resource.pathname.startsWith('/web/grow/') ||
    resource.pathname === '/web/site.css' ||
    resource.pathname === '/web/site.mjs'
  );
}
