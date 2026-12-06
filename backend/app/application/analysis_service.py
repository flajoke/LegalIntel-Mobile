import json
from pathlib import Path

from app.domain.cases.salary_delay import BY_FIELD, CaseInputError, applicable, clear_dependents, normalize, transition
from app.application.analysis_requirements import requirements
from app.domain.rules.salary_analysis import evaluate
from app.infrastructure.knowledge.repository import KnowledgeRepository


class AnalysisService:
    def __init__(self, knowledge: KnowledgeRepository, reference: dict | None = None):
        self.knowledge = knowledge
        self.reference = reference if reference is not None else json.loads(
            (Path(__file__).resolve().parents[1] / "domain/rules/reference_data.json").read_text(encoding="utf-8"))

    def analyze(self, state: dict, options: dict) -> dict:
        # Reuse ALL collector validation, including dependency pruning and confirmation.
        # Only its normalized copy is inspected; the user's stored state is untouched.
        case = transition(state, {"kind": "refresh"})
        options = self.resolve_options(case, options)
        sources = {item["id"]: item for item in self.knowledge.list_documents()}
        valid = all(item_id in sources and sources[item_id]["sha256"] == expected["sha256"]
                    for item_id, expected in self.reference["norms"].items())
        result = evaluate(case, options, self.reference, sources_valid=valid)
        ids = {source for group in (result["findings"], result["next_steps"], result["documents"]) for item in group for source in item["source_ids"]}
        result["sources"] = [sources[item_id] for item_id in sorted(ids) if item_id in sources] if result["status"] != "outside_scope" else []
        result["corpus"] = self.knowledge.status()
        result["options"] = options
        result["requirements"] = requirements(case, options, result)
        return result

    @staticmethod
    def resolve_options(case, options):
        options = {**options, "payments": list(options["payments"])}
        for key, unset in (("deadline_mode", "unverified"), ("amount_basis", "unknown")):
            if options[key] == unset and case["answers"].get(key):
                options[key] = case["answers"][key]
        return options

    def refine(self, state, options, patch, confirm=False):
        previous = transition(state, {"kind": "refresh"})
        patch = dict(patch)
        patch["deadline_mode"] = None if options["deadline_mode"] == "unverified" else options["deadline_mode"]
        patch["amount_basis"] = None if options["amount_basis"] == "unknown" else options["amount_basis"]
        if any(key not in BY_FIELD for key in patch): raise CaseInputError("Неизвестное поле уточнения.")
        supplied = {key: normalize(BY_FIELD[key], value) for key, value in patch.items()}
        answers = dict(previous["answers"])
        for key, value in supplied.items():
            if key in answers and answers[key] != value:
                clear_dependents(answers, key, set(supplied))
        answers.update(supplied)
        if set(supplied) - {q.field for q in applicable(answers)}:
            raise CaseInputError("Уточнение не относится к текущему виду выплаты.")
        case = transition({"version": 1, "description": previous["description"], "answers": answers, "confirmed": False}, {"kind": "refresh"})
        if (previous["confirmed"] or confirm) and case["status"] == "review":
            case = transition(case, {"kind": "confirm"})
        result = self.analyze(case, options)
        case["corpus"] = self.knowledge.status()
        case["sources"] = self.knowledge.sources_for(case["answers"]) if case["status"] in {"review", "complete"} else []
        return {"case": case, "options": result["options"], "analysis": result}
