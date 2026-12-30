# Integração opcional de catálogo externo e tradução

Este pacote é um modelo de integração, não um serviço ativo. O Core não possui
dados de produção, catálogos, domínios de consumidores, credenciais, contas,
fornecedores comerciais nem instalações. Cada consumidor mantém a sua configuração,
fontes, projeções, credenciais, dados de revisão, horários e deployment separados.

## Seleção e preparação

Ao criar um projeto, declarar a origem do catálogo (none, internal, external),
se é multilingue e se é necessário traduzir os textos do catálogo externo.
Consultar o plano antes de instalar. A ausência do manifesto deixa o módulo
desativado. A tradução só pode ser selecionada com catálogo externo, site
multilingue, adaptador explícito e perfil translated_overlay válido. O perfil
preserve_source continua disponível no mecanismo anterior quando se pretende
conservar os textos originais. A importação de dados e a projeção de texto
pertencem ao adaptador do consumidor, nunca ao motor universal.

O manifesto tem quatro estados: disabled, prepared, candidates, production.
Prepared é a entrega inicial da integração: nenhuma chamada ao tradutor e
nenhuma publicação. Candidates permite apenas gerar o checkpoint privado.
Production solicita a possibilidade de promoção, mas não equivale a uma
aprovação. A decisão de ativação permanece externa.

Utilizar examples/external-catalog-integration.example.json como exemplo fictício,
e o perfil content_localization do pacote de idiomas, adaptado ao consumidor.
O comando python -m growth_engine.catalog_integration MANIFEST --profile PROFILE
produz um plano JSON de módulos e requisitos, não instala nem ativa serviços.
Nenhum módulo deve ser escolhido pela presença de um domínio, marca ou nome.

## Componentes a preparar no consumidor selecionado

- Adaptador da fonte externa, IDs estáveis, validação de recolha completa,
  direitos de uso e atualização da projeção privada de texto após importação bem-sucedida.
- Interface, categorias, SEO e rotas explícitas através dos módulos existentes;
  a política geográfica e os idiomas são definidos no perfil do consumidor.
- Worker de candidatos com armazenamento local separado do original, fila de
  revisão, sidecar aprovado, retentativas e limites independentes.
- Adaptador de tradução substituível; o transporte Google LanguageApp é uma
  opção, não uma dependência obrigatória. Não usar serviços pagos por omissão.
- Serviço e timer desativados; hook de sucesso da atualização da fonte e
  retry periódico preparados no ambiente do consumidor.
- Testes de integração, cobertura editorial, SEO internacional e rollback.

O ficheiro examples/catalog-worker.example.json descreve o contrato do worker,
com caminhos fictícios, perfil, manifesto, namespace e revisão imutável do
motor. O consumidor fornece o snapshot privado no formato documentado em
CONTENT_LOCALIZATION.md. Não marcar complete se a recolha falhou. Atualizar
atomicamente o snapshot apenas depois de confirmar a origem, a sua frescura
e integralidade. O limite de idade do ficheiro é uma defesa adicional, não
prova a frescura do fornecedor. Não copiar preços, links, imagens, stock,
credenciais ou registos comerciais completos para o serviço de tradução.

## Adaptador opcional e configuração de credenciais

O módulo growth_engine.google_languageapp usa o protocolo HMAC-SHA256 com
lotes limitados, IDs opacos, línguas explicitamente mapeadas, HTTPS, resposta
validada e redirecionamento restrito. A template
examples/translation/google-languageapp/Code.gs é implantada separadamente
pelo consumidor numa aplicação Apps Script que requer pedidos assinados.
Configurar propriedades externas TRANSLATION_SECRET, TRANSLATION_PAIRS e
TRANSLATION_MAX_CALLS. Não colocar a chave, URL do deployment real ou conta
no Core. Cada implantação tem credenciais próprias, uma lista de pares
permitidos e um limite inferior ou igual às quotas reais da conta; as quotas
podem ser partilhadas ao nível da conta. Serializar as chamadas da mesma
implantação, sincronizar o relógio e verificar a rejeição de pedidos inválidos,
repetidos e excessivos antes de ativar. A existência do código não constitui
uma implantação Google real, validação de quotas ou revisão linguística.

O processo recebe CREDENTIALS_DIRECTORY (por exemplo via LoadCredential do
systemd) com translation-url e translation-secret. Só carrega as credenciais
se houver traduções pendentes. Não guardar nem imprimir segredos. O modo
consumer-adapter suporta um callback próprio através de refresh_candidates.

## Operação após a preparação

Executar no checkout de uma revisão aprovada, com configuração privada externa:

```bash
python -m growth_engine.catalog_worker /external-private/config.json refresh
python -m growth_engine.catalog_worker /external-private/config.json queue
python -m growth_engine.catalog_worker /external-private/config.json publish --confirm-reviewed-publication
```

O último comando exige production e uma revisão inicial completa. Nunca
executá-lo para gerar ou aprovar candidatos. Após a primeira aprovação,
pode ser integrado num job autorizado que só aplica decisões existentes,
preserva os pares aprovados válidos e retira os que deixaram de corresponder
à origem. O estado de produção não autoriza resultados automáticos.

O plano de candidatos reutiliza traduções por campo, idioma, ID e hash,
incluindo segmentos de descrições longas. Não faz novas chamadas quando só
mudam dados não textuais. Remove IDs ausentes de snapshots completos e
reutiliza segmentos válidos; alterações de texto ou termos protegidos
invalidam os campos afetados. Guarda checkpoints após cada lote e roda
pendências em caso de interrupção. Se a fonte mudar, o resultado novo não
é guardado contra o snapshot antigo. Nenhum resultado do tradutor é
publicado diretamente.

A revisão privada precisa de decisão efetiva, autor identificado e aprovação
explícita vinculada ao namespace, revisão do motor, perfil, hash da origem,
hash do candidato e hash do texto revisto. Verificar todos os campos, sentido,
fidelidade, unidades, termos protegidos, advertências, integridade e direitos.
As verificações estruturais não demonstram revisão semântica. Os campos da
decisão são id, language, sourceHash, candidateHash, targetHash, decision
(approved), reviewedFields (lista ordenada) e text opcional (correção revista).
O manifesto privado exige schema, site, engine, profileHash, production_authorized,
reviewedBy e approvals. Separar permissões de escrita da revisão e do worker.
O editor não altera a fonte comercial original; correções editoriais à origem,
se necessárias, são aplicadas no adaptador/projeção com evidência e hashes.
A primeira promoção exige todos os pares atuais aprovados, com origem não vazia.

O leitor público usa exclusivamente read_approved em Python ou
readApprovedCatalog em Node. Nunca recebe o cache de candidatos nem a fila.
Um par ausente, alterado ou não aprovado recua ao idioma original; a integração
de SEO não deve declarar a variante fallback como tradução indexável.
O consumidor mantém canonical, hreflang, sitemap, navegação e API coerentes
com a cobertura real. A publicação do site e o rollback continuam no
consumidor, não no Core.

## Modelo de agendamento e validação

Os ficheiros .service.example e .timer.example são modelos a renderizar
com valores externos, não unidades instaladas. Usar o hook OnSuccess da
importação validada e um retry independente com fuso e horário definidos
pelo consumidor. A importação do original não depende do sucesso da tradução.
A unidade de candidatos não tem autorização de escrita no sidecar publicado
nem no manifesto de revisão. Aplicar limites de tempo/processo/memória,
permissões mínimas, bloqueio de concorrência e armazenamento privado.
A publicação revista corre sob identidade separada e autorizada.

Antes da ativação: validar o adaptador real, a atualização incremental,
alteração e retirada de produtos, interrupção, quotas, isolamento entre
consumidores, todos os textos iniciais, idiomas e SEO, navegadores, recursos,
rollback e o primeiro ciclo agendado real. O CI universal é sintético e não
prova qualquer implantação real, ranking, venda ou tradução comercial.
O limite atual do motor é 2.000 registos e 12.000 pares por perfil, com
ficheiros até 32 MiB; não ultrapassar sem desenho de partição e regressões.

Nenhuma ativação existente, publicação ou mudança de site é consequência
automática de uma nova revisão do Core. Adoção por SHA aprovado e testes no
consumidor são obrigatórios.

### Optional independent incremental reviewer

After initial approval, a consumer can run an authorized reviewer after each
successful refresh. Keep the provider, clock, authorization, transport and
release policy in the consumer. No reviewer is enabled by default.
Use the private output of `catalog_translation.review_queue` and give the
reviewer only pending source and candidate text. Treat that text as untrusted
data. Require individual checks of meaning, language and factual accuracy.
Omit doubtful pairs. A missing candidate needs a provider retry.

Authenticate the response outside Core. Under the consumer's publication lock,
recompute the queue and a SHA-256 snapshot covering consumer, policy, engine,
inputs, previous approvals and review session. Call `catalog_review.bind_review`
with that snapshot, the configured reviewer, field names, pair hash function
and final acceptance predicate. The receipt contains snapshot, reviewedBy and
decisions. Each explicit approval binds id, language, sourceHash, candidateHash,
targetHash, text, sorted reviewedFields and checks in the order meaning,
language, facts. These attestations alone cannot prove semantic quality.
Merge returned rows only into the corresponding pending keys in the consumer's
manifest. Run build_approved, compare unaffected entries, publish atomically
with rollback and check public fallback and routes. Never infer approval from
a successful generation, a schedule or an empty response.
