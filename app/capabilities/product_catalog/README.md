# Product catalogue

The products the bot can reach people for: each has an on-call schedule, contacts, or both. It is
not a list of every product of the organisation (decisions/product-catalog.md).

`api.py` exposes the `ProductCatalog` Protocol (`list_products`, `get_product`), its domain types
(`EntityRef`, `Product`, `ChatGroup`) and `build_product_catalog(services)`. A product is a
component (one deployable service) or a system (several components run as one service), and its key
is its full entity reference, such as `component:default/sre-bot`.

The default source is the instance's own files, provisioned content in Backstage's entity format:
`<content root>/product-catalog/components/<name>.yaml` and `.../systems/<name>.yaml`. An instance
without any boots with an empty catalogue. `content/examples/product-catalog/` shows each shape.

| Field | Meaning |
| --- | --- |
| `metadata.name` | The product's name in the catalogue; equals the file name |
| `metadata.namespace` | `default` when absent; two files may share a name in different namespaces, each in a folder of its own |
| `sre-bot/title-en-US`, `sre-bot/title-fr-FR` | The name people see, both required |
| `sre-bot/on-call` | Who responds to its incidents: `<system>:<schedule id>` |
| `sre-bot/contacts` | Who else to bring in, one per line: a schedule, or `slack-group:<tenant>/<group id>` |
| `spec.owner` | The owning team, a `group:` reference; never a person, and it grants no access |
| `spec.system` | The system a component belongs to; it needs no file here |

The `sre-bot/` fields are annotations. A misspelt one is refused; every other field Backstage
allows is accepted and not read. Whether a schedule exists, and whether it is on-call or a point of
contact, is the on-call capability's answer when it is read.

`make check-content-schemas` checks the files against these rules and against Backstage's own
schemas. `adapters/in_memory.py` is the fake for consumer tests.

## Classification

supporting

## Feature consumers

- planned: TASK-165.1.3
