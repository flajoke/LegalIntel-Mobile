import json
from decimal import Decimal
from pathlib import Path

from app.domain.cases.work import SCENARIOS, collect


def source_ids(case):
    a = case["answers"]
    ids = ["tk-62", "tk-352", "tk-356"]
    if case["scenario"] == "dismissal_dispute":
        ids += ["tk-84.1", "tk-391", "tk-392"]
        ids += {"voluntary": ["tk-80", "tk-78"], "agreement": ["tk-78", "tk-80"], "redundancy": ["tk-81", "tk-180"], "discipline": ["tk-81", "tk-193"], "contract_end": ["tk-84.1"]}.get(a.get("dismissal_basis"), ["tk-81"])
        if a.get("dismissal_stage") == "pressure": ids += ["tk-80", "tk-78"]
    else:
        if a.get("issue_kind") == "terms": ids += ["tk-9", "tk-57"]
        if a.get("issue_kind") in {"conditions", "both"}: ids += ["tk-72", "tk-74"]
        if a.get("issue_kind") in {"overtime", "both"}:
            ids += ["tk-91", "tk-99", "tk-152"]
            if a.get("time_accounting") == "irregular": ids.append("tk-101")
            if a.get("work_time_kind") in {"weekend", "mixed"}: ids.append("tk-153")
            if a.get("work_time_kind") in {"night", "mixed"}: ids.append("tk-154")
    if a.get("employment_type") != "employment": ids += ["tk-16", "tk-19.1"]
    return list(dict.fromkeys(ids))


class WorkAnalysisService:
    def __init__(self, knowledge, reference=None):
        self.knowledge = knowledge
        self.reference = reference if reference is not None else json.loads((Path(__file__).resolve().parents[1] / "domain/rules/work_reference.json").read_text(encoding="utf-8"))

    def decorate(self, case):
        case["corpus"] = self.knowledge.status()
        case["sources"] = self.knowledge.sources_by_ids(source_ids(case)) if case["confirmed"] and case["status"] != "outside_scope" else []
        return case

    def analyze(self, state):
        case = collect(state)
        a = case["answers"]
        requirements, findings, steps = [], [], []
        def require(field):
            q = next((q for q in case["fields"] if q["field"] == field), None)
            if q and not any(x["field"] == field for x in requirements): requirements.append(q)
        def finding(key, title, text, *ids): findings.append({"id": key, "title": title, "text": text, "source_ids": list(ids)})
        def step(key, title, text, *ids): steps.append({"id": key, "title": title, "text": text, "source_ids": list(ids)})
        if not case["confirmed"] and case["question"]: require(case["question"]["field"])
        for key in ("jurisdiction", "employment_type"):
            if not a.get(key): require(key)
        if case["scenario"] == "dismissal_dispute":
            for key in ("dismissal_stage", "dismissal_goal"):
                if not a.get(key): require(key)
        else:
            for key in ("issue_kind", "work_goal"):
                if not a.get(key): require(key)
            if a.get("issue_kind") == "terms" and not a.get("disputed_term"): require("disputed_term")
        sources = {s["id"]: s for s in self.knowledge.list_documents()}
        ids = source_ids(case)
        verified = all(key in sources and sources[key]["sha256"] == self.reference["norms"].get(key, {}).get("sha256") for key in ids)
        dates = [a.get(key) for key in ("order_received_date", "notice_date", "change_notice_date") if a.get(key)]
        if a.get("dismissal_stage") == "dismissed" and a.get("dismissal_date"): dates.append(a["dismissal_date"])
        if a.get("change_date") and a["change_date"] <= case["as_of_date"]: dates.append(a["change_date"])
        period_valid = self.reference["valid_from"] <= case["as_of_date"] <= self.reference["checked_through"] and all(day >= self.reference["valid_from"] for day in dates)
        outside = a.get("jurisdiction") == "other"
        relation = a.get("employment_type") == "employment"
        eligible = case["confirmed"] and not requirements and relation and not outside and verified and period_valid
        status = "outside_scope" if outside else "needs_facts" if requirements or not case["confirmed"] else "needs_review" if not relation or not verified or not period_valid else "ready"
        title = "Нужно уточнить сведения" if status == "needs_facts" else "Ситуация требует отдельной проверки" if status == "needs_review" else "Нужен разбор по праву другой страны" if outside else SCENARIOS[case["scenario"]]
        summary = "Предварительный разбор по сохранённым сведениям, без окончательного вывода о законности действий работодателя"
        difference = None
        if outside:
            summary = "Для работы в другой стране нужны соответствующие нормы права"
        elif not verified or not period_valid:
            finding("edition", "Нужна подходящая редакция норм", "Для дат этой ситуации или обновлённого текста источников правила ещё не сверены — менять реальные даты ради результата не нужно")
        elif not relation:
            finding("relation", "Уточните вид отношений", "ГПХ и отсутствие письменного договора требуют отдельной оценки фактических отношений — трудовые права автоматически не исключаются", "tk-16", "tk-19.1")
        elif case["scenario"] == "dismissal_dispute":
            if a.get("dismissal_stage") == "pressure" or a.get("pressure") == "yes":
                finding("pressure", "Добровольность увольнения", "По вашим словам, работодатель оказывает давление — сохраните переписку и предложенные документы; обстоятельства подписания требуют проверки", "tk-80", "tk-78")
            if a.get("dismissal_basis") == "discipline":
                text = "По вашим словам, письменное объяснение не запрашивали — этот этап процедуры нужно проверить" if a.get("explanation_requested") == "no" else "Проверьте запрос объяснения, документы о проступке и применение дисциплинарного взыскания; одного названия основания недостаточно"
                finding("discipline", "Процедура дисциплинарного увольнения", text, "tk-81", "tk-193")
            elif a.get("dismissal_basis") == "redundancy":
                finding("redundancy", "Предупреждение и вакансии", "Проверьте предупреждение о сокращении и предложение подходящих вакансий; срок и исключения зависят от вида договора и обстоятельств", "tk-81", "tk-180")
            elif a.get("dismissal_basis") in {"voluntary", "agreement"}:
                finding("basis", "Заявление или соглашение", "Сопоставьте подписанные документы, указанную дату и фактические обстоятельства волеизъявления — эти основания увольнения нельзя смешивать", "tk-80", "tk-78")
            order_text = ("Проверьте основание и формулировку приказа, дату прекращения договора и получение документов" if a.get("order_received") == "yes" else "Запросите приказ об увольнении и документы, на которых основано решение работодателя") if a.get("dismissal_stage") == "dismissed" else "Сохраните уведомления и предложенные документы; если увольнение состоится, проверьте приказ, основание и дату прекращения договора"
            finding("order", "Документы об увольнении", order_text, "tk-84.1", "tk-62")
            finding("court", "Обращение в суд", "Споры о восстановлении на работе рассматриваются судом; обращение к работодателю или в инспекцию не заменяет судебное обращение", "tk-391")
            finding("term", "Не откладывайте проверку срока", "Для споров об увольнении предусмотрен короткий срок обращения в суд — один месяц; начало отсчёта связано с получением предусмотренных законом документов, а возможность восстановления срока оценивается отдельно", "tk-392")
            step("documents", "Соберите документы", "Сохраните договор, приказ, уведомления, заявление или соглашение и переписку; фиксируйте даты получения", "tk-62", "tk-84.1")
            step("review", "Проверьте основание и процедуру", "Для оспаривания увольнения и выбора требований обратитесь к юристу с документами, особенно если хотите восстановиться", "tk-391", "tk-392")
        else:
            kind = a.get("issue_kind")
            if kind == "terms":
                finding("terms", "Спорный пункт договора", "Пункт договора нужно сопоставить с обязательными трудовыми гарантиями — подпись под договором сама по себе не решает вопрос о допустимости условия", "tk-9", "tk-57")
            if kind in {"conditions", "both"}:
                text = "По вашим словам, письменное соглашение и уведомление отсутствуют — запросите документы и правовое основание изменения" if a.get("change_agreement") == "no" and a.get("change_notice") == "no" else "Сопоставьте прежние и новые условия, соглашение, уведомление и причины изменения; изменение по соглашению и специальная процедура работодателя проверяются раздельно"
                finding("conditions", "Изменение условий работы", text, "tk-72", "tk-74")
            if kind in {"overtime", "both"}:
                if a.get("scheduled_hours") is not None and a.get("actual_hours") is not None:
                    difference = format((Decimal(a["actual_hours"]) - Decimal(a["scheduled_hours"])).normalize(), "f")
                finding("hours", "Учёт дополнительного времени", "Разница между указанными часами — арифметика, а не автоматически признанные сверхурочные; нужны график, задания работодателя и учёт за соответствующий период", "tk-91", "tk-99")
                if a.get("overtime_initiative") == "self": finding("initiative", "Личная инициатива", "Вы указали, что остались по своей инициативе — это обстоятельство нужно отличать от дополнительной работы по инициативе работодателя", "tk-99")
                if a.get("time_accounting") == "summarized": finding("accounting", "Суммированный учёт", "Сверьте норму и фактически отработанное время за полный учётный период; недельная разница не заменяет эту проверку", "tk-99")
                if a.get("time_accounting") == "irregular": finding("irregular", "Ненормированный рабочий день", "Проверьте условие о ненормированном рабочем дне и характер привлечения к работе — его нельзя автоматически приравнять к обычной сверхурочной работе", "tk-101")
                if a.get("work_time_kind") in {"weekend", "mixed"}: finding("weekend", "Работа в выходные и праздники", "Эти часы проверяются по отдельным правилам — не учитывайте одну и ту же работу дважды как сверхурочную и работу в выходной", "tk-152", "tk-153")
                if a.get("work_time_kind") in {"night", "mixed"}: finding("night", "Ночная работа", "Сверьте ночные часы и предусмотренную для них оплату отдельно", "tk-154")
                finding("payment", "Оплата дополнительной работы", "Проверьте вид часов, порядок учёта, состав оплаты и предоставленный отдых; без этих данных система не назначает сумму доплаты", "tk-152")
            step("records", "Запросите документы", "Попросите копии документов о спорных условиях, графике, учёте времени, заданиях и начислениях, относящихся к вашему случаю", "tk-62")
            step("compare", "Сопоставьте документы и факты", "Сохраните договор, изменения, графики, учёт часов и переписку; при споре об условиях или оплате покажите их юристу либо обратитесь в инспекцию", "tk-352", "tk-356")
        used = set(ids) if not outside else set()
        return {"scenario": case["scenario"], "status": status, "title": title, "summary": summary,
                "requirements": requirements, "findings": findings, "next_steps": steps, "sources": [sources[key] for key in ids if key in used and key in sources],
                "corpus": self.knowledge.status(), "hours_difference": difference, "can_prepare_letter": eligible,
                "limitations": ["Разбор основан на ваших сведениях и не удостоверяет документы или законность увольнения и условий труда",
                                "Специальные категории работников, особые режимы и спорные обстоятельства требуют отдельной правовой проверки",
                                "Поддерживаемая редакция для этого разбора: " + self.reference["valid_from"] + " — " + self.reference["checked_through"],
                                "Разбор не заменяет индивидуальную консультацию юриста и проверку документов"]}
