"""Prioritize observed technical issues and propose small editorial briefs.

Inspired by the workflow patterns of SEO Autopilot / SEOnaut / DispatchSEO,
but implemented from scratch; no third-party source code is embedded.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlsplit

from .gsc import GscRow, country_key, page_opportunities
from .profiles import editorial_in_scope, locale_for, preferred_order

LEVELS = {"critical": "P0", "important": "P1", "opportunity": "P2"}
SORT = {"P0": 0, "P1": 1, "P2": 2}


def _safe_title(value: str) -> str:
    return " ".join(str(value).split())[:120]


def _tokenize(title: str, site: dict) -> set[str]:
    ignored = {"para", "sobre", "como", "a", "o", "de", "da", "do", "em", "com",
               "e", "por", "uma", "um", "site", "produtos"} | set(site.get("ignored_title_terms", []))
    return {token.casefold().strip(",.;:?!") for token in title.split()
            if len(token) >= 4 and token.casefold().strip(",.;:?!") not in ignored}


def suggest_internal_source(target: dict, pages: list[dict], site: dict | None = None) -> dict | None:
    """Pick an already-scanned, related page lacking a link to target.

    Only suggestions. We never mutate content or add links automatically.
    """
    site = site or {}
    target_url = target["url"]
    target_title = _tokenize(target.get("title", ""), site)
    target_path = urlsplit(target_url).path
    def editorial_path(value: str) -> str:
        path = urlsplit(value).path
        prefix = locale_for(value, site)
        return "/" + path[len(prefix):] if prefix else path
    normalized_target = editorial_path(target_url)
    locale = locale_for(target_url, site)
    possibilities = []
    for p in pages:
        if not editorial_in_scope(p["url"], site):
            continue
        if (p["url"] == target_url or target_url in p.get("outbound_internal", [])
                or (normalized_target and editorial_path(p["url"]) == normalized_target)):
            # Never recommend linking alternate-locale or legacy paths of the same page.
            continue
        source_path = urlsplit(p["url"]).path
        if locale and locale_for(p["url"], site) not in (None, locale):
            continue
        shared = len(target_title.intersection(_tokenize(p.get("title", ""), site)))
        if source_path == "/" or source_path in site.get("locale_prefixes", {}):
            shared += 1
        if shared >= 1:
            possibilities.append((shared, p["url"], p))
    if not possibilities:
        return None
    _, _, best = max(possibilities, key=lambda x: (x[0], -len(x[1])))
    return {
        "source": best["url"], "source_title": _safe_title(best.get("title", "")),
        "target": target_url,
        "why": "Sugestão contextual baseada nas páginas já lidas; confirmar relevância editorial e intenção de pesquisa.",
    }


def technical_queue(report: dict, limit: int = 8) -> list[dict]:
    """Use severity from observed checks, deduplicate overlapping alerts per URL."""
    findings = report.get("findings", [])
    pages = report.get("page_signals", [])
    urls = {p.get("url"): p for p in pages}
    chosen = []
    per_url = Counter()
    for f in sorted(findings, key=lambda x: (SORT.get(LEVELS.get(x.get("level")), 9), x.get("url", ""))):
        url = f.get("url", "")
        if not url or per_url[url] >= 2:
            continue
        level = LEVELS.get(f.get("level"), "P2")
        evidence = "reproduced on-page audit" if url in urls else "public crawl observation"
        chosen.append({
            "priority": level, "kind": "technical", "url": url,
            "problem": _safe_title(f.get("problem", "")),
            "recommended_action": _safe_title(f.get("recommendation", "")),
            "evidence": evidence,
            "automatic_fix": False,
        })
        per_url[url] += 1
        if len(chosen) >= limit:
            break
    return chosen


def commercial_briefs(report: dict, site: dict, gsc_rows: list[GscRow] | None = None,
                      limit: int = 2) -> list[dict]:
    """Two bounded editorial brief suggestions per site, not invented articles."""
    pages = [p for p in report.get("page_signals", []) if editorial_in_scope(p["url"], site)]
    by_url = {p["url"]: p for p in pages}
    ideas = [item for item in report.get("growth_opportunities", []) if item.get("url") in by_url]
    country = site.get("gsc_country")
    if country and gsc_rows is not None:
        gsc_rows = [row for row in gsc_rows if row.country and country_key(row.country) == country_key(country)]
    focus = site.get("focus_path_contains", [])
    commercial_urls = {url for url in by_url if any(part in urlsplit(url).path for part in focus)}
    gsc = page_opportunities(
        gsc_rows or [], commercial_urls, early_stage=site.get("gsc_profile") == "early_site"
    ) if gsc_rows is not None else []
    opportunity_by_page = {}
    for item in gsc:
        opportunity_by_page.setdefault(item["page"], item)
        # Search-demand evidence can reveal an opportunity on an otherwise rich page.
        # Without that data, the scanner must not invent missing buyer guides.
        url = item["page"]
        if (url in commercial_urls
                and not any(old.get("url") == url for old in ideas)):
            ideas.append({"url": url, "title": by_url[url].get("title", ""),
                          "incoming_links": by_url[url].get("incoming_links", 0)})
    def order(item):
        g = opportunity_by_page.get(item["url"])
        path = urlsplit(item["url"]).path
        category_first = 0 if any(path.startswith(p) for p in site.get("category_path_prefixes", [])) else 1
        locale = preferred_order(item["url"], site)
        return (0 if g and g["signal"] == "established" else (1 if g else 2),
                -(g["impressions"] if g else 0),
                category_first, locale, item.get("incoming_links", 0), item["url"])
    chosen = []
    for idea in sorted(ideas, key=order):
        page = by_url.get(idea.get("url"))
        if not page:
            continue
        g = opportunity_by_page.get(page["url"])
        title = _safe_title(page.get("title", "")) or "Página a melhorar"
        link = suggest_internal_source(page, pages, site)
        sections = site.get("editorial_sections") or [
            "Dúvidas reais do comprador sobre esta categoria",
            "Comparação factual das opções e respetivas limitações",
            "Perguntas frequentes e navegação interna relevante",
        ]
        chosen.append({
            "url": page["url"], "working_title": title,
            "intent": "Ajudar o comprador a escolher, sem repetir informação genérica do fornecedor.",
            "why": (f"Pesquisa observada: {g['impressions']} impressões, "
                    f"{g['clicks']} cliques, posição média {g['position']} (linha GSC). "
                    + g["reason"]
                    if g else "Oportunidade editorial heurística observada na página pública; procura ainda não confirmada."),
            "gsc_query": g["query"] if g else None,
            "review_only_early_signal": bool(g and g["signal"] == "early_signal"),
            "suggested_sections": sections, "internal_link_suggestion": link,
            "review_checks": [
                "Confirmar fontes, termos e detalhes atuais antes de escrever",
                "Não inventar eficácia, preços, stock, avaliações ou entregas",
                "Distinguir informação original de descrição do fornecedor",
                "Rever manualmente o texto e publicar apenas por PR aprovado",
            ],
            "state": "proposal_only",
        })
        if len(chosen) >= limit:
            break
    return chosen


def commercial_price_queue(report: dict, site: dict, limit: int = 2) -> list[dict]:
    """Bounded owner review of visible old-price notices, not an automatic refresh."""
    policy = site.get("commercial_cards", {})
    prefixes = policy.get("price_review_path_prefixes", [])
    if not prefixes:
        return []
    if report.get("partial_scan", True):
        return []
    pages = []
    for page in report.get("page_signals", []):
        if not any(urlsplit(page["url"]).path.startswith(p) for p in prefixes):
            continue
        cards = page.get("commercial_cards", {})
        count = cards.get("old_price_notices", 0)
        total = cards.get("cards", 0)
        if type(count) is int and type(total) is int and 0 < count <= total:
            pages.append((count, total, page["url"]))
    return [{
        "priority": "P2", "kind": "commercial", "url": url,
        "problem": f"{count}/{total} cartões apresentam aviso de antiguidade do preço observado",
        "recommended_action": (
            "Rever primeiro as ofertas com aviso na fonte autorizada; "
            "preservar URLs manuais e não atualizar preços automaticamente"
        ),
        "evidence": "public card markup, not proof of inaccurate price or demand",
        "automatic_fix": False,
    } for count, total, url in sorted(pages, key=lambda x: (-x[0], x[2]))[:max(0, limit)]]


def plan(report: dict, site: dict, gsc_rows: list[GscRow] | None = None,
         gsc_diagnostics: dict | None = None) -> dict:
    queue = technical_queue(report, limit=8)
    queue.extend(commercial_price_queue(report, site))
    briefs = commercial_briefs(report, site, gsc_rows=gsc_rows, limit=2)
    for item in briefs:
        queue.append({
            "priority": "P2", "kind": "editorial", "url": item["url"],
            "problem": "Oportunidade de reforçar informação útil para quem quer comprar",
            "recommended_action": ("Confirmar a procura com mais dados antes de qualquer edição"
                                   if item["review_only_early_signal"] else
                                   "Preparar guia original a partir do briefing e validar antes de publicar"),
            "evidence": "GSC export row + sampled HTML" if item["gsc_query"] else "sampled HTML only, unverified demand",
            "automatic_fix": False,
        })
    return {
        "version": "0.3.0", "site": site["id"],
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_audit": {
            "checked_at_utc": report.get("checked_at_utc"),
            "pages_scanned": report.get("pages_scanned", 0),
            "sitemap_urls": report.get("sitemap_urls", 0),
            "partial_scan": report.get("partial_scan", True),
        },
        "gsc": {
            "status": "provided_export" if gsc_rows is not None else "not_connected",
            "diagnostics": gsc_diagnostics,
            "caution": "No GSC access means no claim of keyword rankings, search clicks or sales."
                       if gsc_rows is None else
                       "CSV rows may be truncated or anonymized; cannot infer total traffic, rank uplift or causality.",
        },
        "editorial_scope": {
            "country_filter": site.get("gsc_country"),
            "path_prefixes": site.get("editorial_path_prefixes"),
            "technical_coverage": "all_audited_public_pages",
        },
        "priority_queue": queue,
        "briefs": briefs,
        "guardrails": {
            "max_briefs_per_site": 2,
            "change_policy": "manual_review_and_site_specific_pull_request",
            "traffic_policy": "no_synthetic_clicks_or_visitors",
            "privacy": "Search Console queries must not be published into public GitHub issues or artifacts.",
        },
    }


def markdown(result: dict, public: bool = True) -> str:
    """Public mode deliberately hides raw query text and exact GSC metrics."""
    s = result["source_audit"]
    lines = [
        f"# Plano de crescimento - {result['site']}",
        "", f"Data UTC: {result['generated_at_utc']}",
        f"Auditoria: {s['pages_scanned']} páginas analisadas de {s['sitemap_urls']} no sitemap.",
        f"Search Console: {'dados de exportação fornecidos (privados)' if result['gsc']['status'] == 'provided_export' else 'não ligado neste job'}.",
        "", "## Prioridades propostas (não publicadas)", "",
    ]
    scope = result.get("editorial_scope", {})
    if scope.get("country_filter") or scope.get("path_prefixes"):
        country = scope.get("country_filter") or "sem filtro por país"
        prefixes = ", ".join(scope.get("path_prefixes") or []) or "todas as rotas"
        lines[6:6] = [f"Âmbito editorial: {country}; {prefixes}. Auditoria técnica integral da amostra.", ""]
    for task in result["priority_queue"][:10]:
        lines.append(
            f"- **{task['priority']} / {task['kind']}** [{task['url']}]({task['url']}): "
            f"{task['problem']}. Próxima ação: {task['recommended_action']}."
        )
    if not result["priority_queue"]:
        lines.append("Sem ações propostas nesta amostra.")
    lines.extend(["", "## Briefings editoriais - máximo 2 por site", ""])
    for b in result["briefs"]:
        lines.extend([f"### [{b['working_title']}]({b['url']})",
            "",
            ("Motivo: observações de Search Console (detalhes confidenciais)." if public and b["gsc_query"]
             else f"Motivo: {b['why']}"),
            ("Sinal preliminar: confirmar com novos dados; não publicar automaticamente."
             if b.get("review_only_early_signal") else ""),
            "", f"Objetivo: {b['intent']}", "", "Estrutura a estudar:"])
        for section in b["suggested_sections"]:
            lines.append(f"- {section}")
        if b["internal_link_suggestion"]:
            l = b["internal_link_suggestion"]
            lines.append(f"- Ligação contextual possível: [{l['source']}]({l['source']}) → [{l['target']}]({l['target']}); confirmar pertinência")
        lines.extend(["", "Verificações antes da aprovação:"])
        for check in b["review_checks"]:
            lines.append(f"- {check}")
        if not public and b["gsc_query"]:
            lines.append(f"- Consulta de pesquisa (uso privado): {b['gsc_query']}")
        lines.append("")
    if not result["briefs"]:
        lines.append("Sem briefings elegíveis nesta amostra; não inventar oportunidades.")
    lines.extend(["", "**Limites:** Não mede vendas nem indexação; não gera visitas fictícias e não altera sites em produção.",
                  "Prioridades heurísticas precisam de revisão humana; não são um score oficial do Google.", ""])
    return "\n".join(lines)
