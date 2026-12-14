# Pacote universal de idioma e localização de conteúdos

O Core reúne a política país→idioma, o contrato de rotas públicas e o motor
opcional de cache de conteúdos. Um consumidor novo importa a revisão aprovada
do Core e usa o [perfil inicial de cinco línguas](../examples/language-pack.example.json)
como ponto de partida. Não há domínio, fornecedor, catálogo, base IP, modelo,
segredo ou caminho de produção no pacote. Cada consumidor valida a sua
infraestrutura e configura os campos e rotas reais. A ausência da configuração
mantém o comportamento atual; nunca muda um site existente automaticamente.

## Dois modos, um só conteúdo de origem

- preserve_source: interface e categorias com dicionário revisto, mantendo
  títulos e descrições originais quando essa é a opção editorial.
- translated_overlay: tradução incremental dos campos de texto expressamente
  autorizados. O fornecedor ou a base editorial original continua soberano.

O perfil externo content_localization define source_language, target_languages,
fields (nome de campo de texto e comprimento máximo em unidades UTF-16),
max_items e mode. O perfil é validado por load_config; a auditoria SEO não
executa traduções. O dicionário de interface permanece propriedade do consumidor
e translate_label / translateLabel faz somente correspondência exata. Pode usar
os dicionários existentes sem os reescrever.

O adaptador do consumidor cria uma projeção normalizada, com dados públicos
autorizados e completos, nunca o registo comercial inteiro:

~~~json
{"schema":1,"site":"example","complete":true,"records":[
  {"id":"item-1","text":{"name":"Artigo Marca","description":"Medida 20 cm"},
   "protected":["Marca"]}
]}
~~~

IDs estáveis, apenas campos de texto configurados e termos protegidos.
A projeção deve ser atualizada atomicamente após a validação do catálogo ou
conteúdo de origem. Não sinalizar complete se faltar uma parte da fonte,
estiver desatualizada ou tiver havido erro de recolha. O consumidor controla
esses critérios, incluindo reduções intencionais de catálogo. Um snapshot
autoritativo vazio remove todos os textos; uma recolha incompleta é recusada.

## Atualização automática (Linux/POSIX opcional)

~~~python
from growth_engine.localization_refresh import refresh_file

# O site escolhe um adaptador offline aprovado; sem modelos embutidos.
# translate(text, source_language, target_language) devolve exatamente
# {"text": resultado, "review_required": bool}.
report = refresh_file(policy, site_id, approved_engine_revision,
                      absolute_private_text_snapshot, translate,
                      max_attempts=24, budget_seconds=240)
~~~

Chamar após uma atualização de origem e num retry periódico independente,
sem bloquear a publicação do original. O motor valida primeiro a fonte
completa, reaproveita pares válidos com o mesmo ID, hash da fonte, perfil,
site e revisão do motor, elimina IDs retirados, invalida alterações de texto,
e roda os pares pendentes de forma justa. Uma falha ou revisão obrigatória
não apaga os outros pares. Não se repete inferência se só os preços/stock
mudaram e a projeção de texto ficou igual. O helper tem um lock exclusivo,
escrita atómica privada e verificação de snapshot antes da publicação;
o leitor também confere o hash por registo em todas as consultas.
A fonte nunca é escrita pelo helper. Nenhum conteúdo, ID ou erro interno
entra nos totais devolvidos. O consumidor pode agregar totais e alarmar se
as pendências persistirem. Limite de ficheiros 32 MiB; lotes configuráveis.
O orçamento é cooperativo entre pares; definir também timeout de processo,
CPU/RAM/disco, sandbox sem rede e recuperação no serviço do consumidor.
O helper não instala timers nem aprova modelos.

## Apresentação em Python ou Node

~~~python
from growth_engine.content_localization import localize_content, translate_label

view = localize_content(policy, site_id, approved_engine_revision,
                        projected_record, language, local_overlay)
~~~

~~~js
import {localizeContent, translateLabel} from "./adapters/content-localization.mjs";
const view = localizeContent(policy, siteId, approvedEngineRevision,
                             projectedRecord, language, localOverlay);
~~~

O resultado contém exclusivamente text e language (idioma realmente
disponível). O consumidor aplica esses campos ao HTML, pesquisa, API,
metadados e detalhe, mantendo o resto do registo intacto. Não passar o
overlay inteiro ao browser. Se faltar uma tradução, o perfil/revisão ou
hash não coincidir, o site usa o texto original com a língua correta.
O leitor repete validações de texto, sequência numérica e termos protegidos
exatos. Não confundir isto com revisão de unidades, advertências, sentido
ou direitos comerciais. Um adaptador que sinaliza review_required não
publica aquele par automaticamente. Antes de ativar, verificar licenças de
modelos e datasets, direitos do conteúdo, atribuição, semântica e capacidade
real. Configurar a revisão do motor de modo imutável; mudar a revisão
invalida as traduções antigas. As rotas explícitas, hreflang, canonicals,
sitemap e idioma do conteúdo devem ser coerentes com a política editorial
do consumidor; nenhum texto novo cria URLs automaticamente.

## Fornecedor e links comerciais

O motor não abre, traduz, reescreve nem cria links de afiliação, não altera
preço, moeda, disponibilidade, marca, imagem, expedição ou checkout.
Rotas de saída/compra ficam excluídas da política de idioma. O consumidor
continua a encaminhar para o mesmo destino validado e preserva tracking e
parâmetros. O idioma no site externo pertence ao fornecedor; o Core não
pode obrigá-lo a selecionar determinada língua. Não gerar cliques para
testar vendas. A opção preserve_source é apropriada quando se pretende
manter o título comercial do fornecedor e traduzir apenas a interface.

## Integração e gates

1. Obter o Core pelo SHA aprovado e copiar apenas os adaptadores necessários.
2. Configurar o perfil de cinco línguas ou outro perfil externo, a fonte local
   confiável de países e as allowlists reais. Conservar rotas e cache privados.
3. Ligar os dicionários existentes. Se for necessária tradução dinâmica,
   projetar texto, aprovar um motor local e executar a avaliação integral
   e revisão semântica do consumidor. Não usar serviços pagos por omissão.
4. Ligar a atualização de fonte e retry à função de refresh com os limites
   apropriados. Testar alterações em massa, remoção, falhas e fallback,
   isolamento entre sites, interrupções e recuperação. Medir a latência
   de atualização no consumidor; o Core não promete tradução instantânea.
5. Validar HTML, links originais, API, navegadores, SEO e desempenho do site.
   Publicar apenas após aprovação, preservar rollback e retirar só resíduos
   comprovadamente inativos. Cada consumidor tem a sua cache e runtime;
   não copiar configurações comerciais, segredos ou dados entre projetos.

CI usa exclusivamente exemplos fictícios e testa o mesmo sidecar Python/JS.
Não há instalação nem prova de qualidade de qualquer modelo de tradução.

## Adaptador com contexto de registo (opcional)

Para catálogos que protegem marcas, nomes próprios ou terminologia de cada
ficha, o texto isolado pode não identificar os termos protegidos corretos.
O consumidor pode usar o mesmo motor sem duplicar cache, rotação e validação:
passar translate=None e translate_record(record, source_language,
target_language), devolvendo {"text": {campo: texto}, "review_required": bool}.
A chamada recebe exclusivamente uma cópia da projeção de texto validada.
Nunca recebe o registo comercial inteiro. O resultado de revisão bloqueia
publicação e reutilização automática como anteriormente.

Um predicado opcional accept_pair(record, pair, language) (acceptPair no
leitor Node, último argumento) pode acrescentar verificações de integridade
específicas do consumidor. Só aceita true booleano; uma exceção ou falso
rejeita o candidato. Não substitui nenhuma validação do Core e aplica-se
igualmente à reutilização da cache e ao leitor. Os callbacks não alteram
a fonte nem o par armazenado. A revisão imutável do motor deve identificar
modelos, adaptador e política de aceitação. O modo antigo, com callback
por campo, mantém a interface e comportamento. Testes fictícios verificam
contexto por registo, mutações de callbacks, reaproveitamento, rejeições
independentes e fallback do leitor. Não é uma aprovação de modelos reais.
