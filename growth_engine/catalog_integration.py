"""Declarative, opt-in installation plan. Never installs or enables a service."""
from __future__ import annotations

import argparse
import json
from .content_localization import validate_content_localization

KEYS = {"schema", "catalog_source", "multilingual", "translate_catalog",
        "translation_adapter", "activation"}

def installation_plan(manifest=None, profile=None):
    """Select the consumer's modules without probing any live site."""
    if manifest is None:
        manifest = {"schema": 1, "catalog_source": "none", "multilingual": False,
                    "translate_catalog": False, "translation_adapter": None,
                    "activation": "disabled"}
    if (not isinstance(manifest, dict) or set(manifest) != KEYS
            or type(manifest["schema"]) is not int or manifest["schema"] != 1
            or manifest["catalog_source"] not in ("none", "internal", "external")
            or type(manifest["multilingual"]) is not bool
            or type(manifest["translate_catalog"]) is not bool):
        raise ValueError("Invalid consumer module manifest")
    translate = manifest["translate_catalog"]
    adapter = manifest["translation_adapter"]
    activation = manifest["activation"]
    external = manifest["catalog_source"] == "external"
    multilingual = manifest["multilingual"]
    if translate:
        if (not external or not multilingual or activation not in ("prepared", "candidates", "production")
                or adapter not in ("google-languageapp", "consumer-adapter")):
            raise ValueError("External multilingual catalogue translation must be explicitly configured")
        if validate_content_localization(profile)["mode"] != "translated_overlay":
            raise ValueError("Catalogue translation requires the translated overlay profile")
    elif adapter is not None or activation != "disabled":
        raise ValueError("Unselected translation module must remain disabled")
    modules = ["seo", "seo_readiness", "growth"]
    if multilingual:
        modules += ["language_routing", "interface_dictionary", "localized_seo"]
    if external:
        modules += ["external_catalog_contract", "source_refresh"]
    requirements = []
    if translate:
        modules += ["catalog_candidates", "catalog_review", "catalog_overlay", "translation_retry", adapter]
        requirements = ["configure_consumer_source_projection", "validate_source_freshness_and_rights",
                        "configure_isolated_credentials_and_provider_limits",
                        "install_disabled_worker_and_post_refresh_hook",
                        "test_candidate_generation_and_incremental_refresh",
                        "review_all_initial_pairs", "validate_public_routes_seo_and_rollback",
                        "explicitly_authorize_activation"]
    return {"schema": 1, "modules": modules, "activation": activation,
            "translation_selected": translate, "provider_calls_permitted": translate and activation in ("candidates", "production"),
            "production_requested": translate and activation == "production",
            "production_authorized": False, "requirements": requirements}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    parser.add_argument("--profile", help="External localization profile JSON")
    args = parser.parse_args()
    with open(args.manifest, encoding="utf-8") as f:
        manifest = json.load(f)
    profile = None
    if args.profile:
        with open(args.profile, encoding="utf-8") as f:
            profile = json.load(f)
    print(json.dumps(installation_plan(manifest, profile), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
