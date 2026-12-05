from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.controllers.chat import ChatProposalCard
from app.controllers.dto import AnalysisScenario
from app.domain.services.validation import PROCESS_SCHEMA, TO_BE_SCHEMA


def build_openapi(app: FastAPI):
    if app.openapi_schema is not None:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    components = schema["components"]["schemas"]
    for name, official in (("OfficialProcess", PROCESS_SCHEMA), ("OfficialToBe", TO_BE_SCHEMA)):
        components[name] = {k: v for k, v in official.items() if k not in {"$id", "$schema"}}
    analysis_input = AnalysisScenario.model_json_schema(ref_template="#/components/schemas/{model}")
    components["AnalysisScenario"] = analysis_input
    proposal_card = ChatProposalCard.model_json_schema(ref_template="#/components/schemas/{model}")
    proposal_card.pop("$defs", None)  # Comparison and its nested DTOs are already registered by the REST routes.
    components["ChatProposalCard"] = proposal_card
    paths = schema["paths"]
    paths["/api/v1/processes/import"]["post"]["requestBody"]["content"]["application/json"]["schema"] = {"$ref": "#/components/schemas/OfficialProcess"}
    paths["/api/v1/processes/{id}/scenarios"]["post"]["requestBody"]["content"]["application/json"]["schema"] = {
        "oneOf": [{"$ref": "#/components/schemas/OfficialToBe"}, {"$ref": "#/components/schemas/AnalysisScenario"}]
    }
    app.openapi_schema = schema
    return schema
