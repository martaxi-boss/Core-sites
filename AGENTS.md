# Universal Core integration rules

Core-sites is an independent reusable engine. Never include a real shop name,
domain, commercial supplier, product catalogue, account, credential, deployment
URL, production path, reports or live site-specific configuration in this tree.

When integrating a new website, begin with the external site configuration
contract and select only the applicable modules. The baseline SEO/growth
components are reusable for all sites. International routing and interface
localization require a consumer policy. External catalogue import requires
a consumer-specific supplier adapter. Do not select automatic catalogue
translation unless the new project has an external catalogue, is multilingual,
and explicitly requires translation of the external text.

For eligible projects, use docs/EXTERNAL_CATALOG_INTEGRATION.md and the
machine-readable installation plan. Prepare the complete optional candidate
worker, provider adapter, private source projection, approval workflow,
public approved reader, post-refresh hook, retry schedule and consumer tests.
Leave the service disabled (prepared) until explicit configuration and
activation. No real data or credentials in Core. Do not recreate the existing
generic mechanisms or bypass editorial approval. A live site must only adopt a
reviewed Core revision after its own tests. The Core itself never deploys sites.
