"""Fact collectors for dismissal disputes and working conditions."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from app.domain.cases.salary_delay import Question, CaseInputError, normalize, options, parse_date, today

SCENARIOS = {"salary_delay": "Задержка зарплаты", "dismissal_dispute": "Спор об увольнении", "work_conditions": "Условия труда и переработки"}
COMMON = (
    Question("jurisdiction", "Страна работы", "Речь о работе в России?", options=options(("russia", "Да, в России"), ("other", "В другой стране"))),
    Question("employment_type", "Оформление работы", "Как оформлена ваша работа?", options=options(("employment", "Трудовой договор"), ("civil", "ГПХ или самозанятость"), ("unwritten", "Без письменного договора"))),
)
DOCUMENTS = Question("case_documents", "Документы и подтверждения", "Какие документы или подтверждения у вас есть?", "multi", options=options(
    ("contract", "Трудовой договор"), ("order", "Приказ об увольнении"), ("notice", "Письменное уведомление"),
    ("agreement", "Соглашение или заявление"), ("schedule", "График работы"), ("timesheet", "Учёт часов"),
    ("messages", "Переписка"), ("payslip", "Расчётный листок"), ("other", "Другие"), ("none", "Пока нет")))
DISMISSAL = COMMON + (
    Question("dismissal_stage", "Что произошло", "Вас уже уволили, предупредили об увольнении или требуют написать заявление?", options=options(("dismissed", "Уже уволили"), ("notified", "Предупредили об увольнении"), ("pressure", "Требуют уйти самому"))),
    Question("dismissal_basis", "Основание увольнения", "Какое основание указано или предложено работодателем?", options=options(("voluntary", "По собственному желанию"), ("agreement", "По соглашению сторон"), ("redundancy", "Сокращение или ликвидация"), ("discipline", "Прогул или другое дисциплинарное основание"), ("contract_end", "Окончание договора"), ("other", "Другое"))),
    Question("dismissal_date", "Дата увольнения", "Какого числа вас уволили?", "date"),
    Question("pressure", "Давление работодателя", "Вас принуждали подать заявление или подписать соглашение?", options=options(("yes", "Да"), ("no", "Нет"))),
    Question("agreement_signed", "Подписание документов", "Вы уже подписали заявление или соглашение об увольнении?", options=options(("yes", "Да"), ("no", "Нет"))),
    Question("order_received", "Приказ об увольнении", "Вы получили приказ об увольнении или его копию?", options=options(("yes", "Да"), ("no", "Нет"))),
    Question("order_received_date", "Получение приказа", "Когда вы получили приказ или его копию?", "date"),
    Question("explanation_requested", "Письменное объяснение", "Работодатель запрашивал у вас письменное объяснение проступка?", options=options(("yes", "Да"), ("no", "Нет"))),
    Question("notice_received", "Предупреждение об увольнении", "Вы получили письменное предупреждение о сокращении или увольнении?", options=options(("yes", "Да"), ("no", "Нет"))),
    Question("notice_date", "Получение предупреждения", "Когда вы получили предупреждение?", "date"),
    Question("vacancies_offered", "Предложение другой работы", "Работодатель предлагал вам имеющиеся вакансии?", options=options(("yes", "Да"), ("no", "Нет"))),
    Question("dismissal_goal", "Что хотите получить", "Что для вас сейчас важнее?", options=options(("reinstate", "Оспорить увольнение и восстановиться"), ("change_reason", "Изменить формулировку увольнения"), ("documents", "Получить документы и объяснение"), ("understand", "Понять свои возможности"))),
    DOCUMENTS,
)
CONDITIONS = COMMON + (
    Question("issue_kind", "Вид проблемы", "Что вызывает спор: пункт договора, изменение условий или дополнительная работа?", options=options(("terms", "Спорный пункт договора"), ("conditions", "Изменили условия работы"), ("overtime", "Переработки"), ("both", "Изменение условий и переработки"))),
    Question("disputed_term", "Спорное условие", "Какой пункт или требование вызывает сомнения?", "text", "Коротко приведите формулировку, например про штрафы или обязанности"),
    Question("contract_signed", "Подписание договора", "Вы уже подписали договор с этим условием?", options=options(("yes", "Да"), ("no", "Нет"))),
    Question("changed_conditions", "Какие условия изменили", "Что изменилось в вашей работе?", "multi", options=options(("pay", "Оплата"), ("schedule", "График"), ("duties", "Обязанности"), ("place", "Место работы"), ("other", "Другое"))),
    Question("change_date", "Дата изменения условий", "Когда изменили или собираются изменить условия?", "date"),
    Question("change_agreement", "Письменное соглашение", "Вы подписали письменное соглашение об изменении условий?", options=options(("yes", "Да"), ("no", "Нет"))),
    Question("change_notice", "Письменное уведомление", "Вам выдавали письменное уведомление с причинами изменения условий?", options=options(("yes", "Да"), ("no", "Нет"))),
    Question("change_notice_date", "Дата уведомления", "Когда вы получили это уведомление?", "date"),
    Question("overtime_initiative", "Кто предложил дополнительную работу", "Работать сверх обычного времени потребовал работодатель или вы остались по своей инициативе?", options=options(("employer", "Потребовал работодатель"), ("self", "По своей инициативе"))),
    Question("time_accounting", "Учёт рабочего времени", "Как учитывается ваше рабочее время?", options=options(("daily", "По дням или неделям"), ("summarized", "За учётный период, например квартал"), ("irregular", "Ненормированный рабочий день"))),
    Question("work_time_kind", "Когда выполнялась работа", "Дополнительная работа была в обычные рабочие дни, выходные или ночью?", options=options(("regular", "В обычные рабочие дни"), ("weekend", "В выходные или праздники"), ("night", "Ночью"), ("mixed", "Разные варианты"))),
    Question("hours_period", "За какой период", "За какой период вы сравниваете отработанные часы?", "text", "Например: ноябрь 2026 или 1–7 декабря 2026"),
    Question("scheduled_hours", "Часы по графику", "Сколько часов за этот период предусмотрено вашим графиком?", "text", "Число часов, например 160 или 7,5"),
    Question("actual_hours", "Фактически отработано", "Сколько часов за тот же период вы фактически отработали?", "text", "Сравниваем один и тот же период"),
    Question("overtime_consent", "Согласие на дополнительную работу", "Вы давали письменное согласие на дополнительную работу?", options=options(("yes", "Да"), ("no", "Нет"))),
    Question("overtime_payment", "Оплата дополнительной работы", "Как компенсировали дополнительную работу?", options=options(("none", "Не компенсировали"), ("partial", "Оплатили частично"), ("full", "Оплатили полностью"), ("time_off", "Предоставили отдых"))),
    Question("work_goal", "Что хотите получить", "Чего вы хотите добиться?", options=options(("pay", "Проверить учёт и оплату часов"), ("restore", "Разобраться с изменением условий"), ("documents", "Получить документы"), ("understand", "Понять свои возможности"))),
    DOCUMENTS,
)
CATALOG = {"dismissal_dispute": DISMISSAL, "work_conditions": CONDITIONS}


def fields_for(scenario, answers):
    if scenario not in CATALOG: raise CaseInputError("Неизвестный трудовой сценарий")
    result = []
    for q in CATALOG[scenario]:
        f = q.field
        if scenario == "dismissal_dispute":
            if f == "dismissal_date" and answers.get("dismissal_stage") not in {"dismissed", "notified"}: continue
            if f == "dismissal_date" and answers.get("dismissal_stage") == "notified": q = replace(q, label="Планируемая дата увольнения", prompt="На какое число назначено увольнение?")
            if f == "order_received" and answers.get("dismissal_stage") != "dismissed": continue
            if f == "order_received_date" and (answers.get("dismissal_stage") != "dismissed" or answers.get("order_received") != "yes"): continue
            if f in {"pressure", "agreement_signed"} and answers.get("dismissal_basis") not in {"voluntary", "agreement"} and answers.get("dismissal_stage") != "pressure": continue
            if f == "explanation_requested" and answers.get("dismissal_basis") != "discipline": continue
            if f == "notice_received" and answers.get("dismissal_basis") != "redundancy" and answers.get("dismissal_stage") != "notified": continue
            if f == "notice_date" and answers.get("notice_received") != "yes": continue
            if f == "vacancies_offered" and answers.get("dismissal_basis") != "redundancy": continue
        else:
            if f in {"disputed_term", "contract_signed"} and answers.get("issue_kind") != "terms": continue
            if f in {"changed_conditions", "change_date", "change_agreement", "change_notice", "change_notice_date"} and answers.get("issue_kind") not in {"conditions", "both"}: continue
            if f == "change_notice_date" and answers.get("change_notice") != "yes": continue
            if f in {"overtime_initiative", "time_accounting", "work_time_kind", "hours_period", "scheduled_hours", "actual_hours", "overtime_consent", "overtime_payment"} and answers.get("issue_kind") not in {"overtime", "both"}: continue
        result.append(q)
    return result


def normalize_fact(q, value):
    if q.field in {"scheduled_hours", "actual_hours"} and value is not None:
        try: number = Decimal(value.replace(" ", "").replace(",", "."))
        except (InvalidOperation, AttributeError): raise CaseInputError("Укажите число часов или выберите «Не знаю»") from None
        if not number.is_finite() or not 0 <= number <= 10000 or number.as_tuple().exponent < -2:
            raise CaseInputError("Укажите от 0 до 10000 часов, не более двух знаков после запятой")
        return format(number.normalize(), "f")
    return normalize(q, value)


def display(q, value):
    if value is None: return "Неизвестно"
    if q.kind in {"choice", "multi"}: return ", ".join(o.label for o in q.options if o.value in value.split(","))
    if q.kind == "date": return parse_date(value).strftime("%d.%m.%Y")
    return value


def collect(state=None, *, scenario=None, description="", patch=None, confirm=False, as_of_date=None):
    scenario = state["scenario"] if state else scenario
    all_fields = {q.field: q for q in CATALOG.get(scenario, ())}
    if not all_fields: raise CaseInputError("Выберите тему трудовой ситуации")
    description = state.get("description", "") if state else description
    raw = dict(state.get("answers", {})) if state else {}
    if set(raw) - set(all_fields): raise CaseInputError("В ситуации есть неизвестные поля")
    answers = {key: normalize_fact(all_fields[key], value) for key, value in raw.items()}
    patch = patch or {}
    if set(patch) - set(all_fields): raise CaseInputError("Неизвестное поле уточнения")
    changed = {k for k, v in patch.items() if answers.get(k) != v}
    dependencies = {"dismissal_stage": {"dismissal_basis", "dismissal_date", "order_received", "order_received_date", "pressure", "agreement_signed", "notice_received", "notice_date", "explanation_requested", "vacancies_offered"},
                    "dismissal_basis": {"pressure", "agreement_signed", "notice_received", "notice_date", "explanation_requested", "vacancies_offered"}, "order_received": {"order_received_date"},
                    "notice_received": {"notice_date"}, "change_notice": {"change_notice_date"}, "issue_kind": {"disputed_term", "contract_signed", "changed_conditions", "change_date", "change_agreement", "change_notice", "change_notice_date", "overtime_initiative", "time_accounting", "work_time_kind", "hours_period", "scheduled_hours", "actual_hours", "overtime_consent", "overtime_payment"}}
    for key in changed:
        for child in dependencies.get(key, set()) - set(patch): answers.pop(child, None)
    answers.update({key: normalize_fact(all_fields[key], value) for key, value in patch.items()})
    qs = fields_for(scenario, answers)
    active = {q.field for q in qs}
    if set(patch) - active: raise CaseInputError("Сначала уточните обстоятельства, к которым относится этот ответ")
    answers = {key: value for key, value in answers.items() if key in active}
    as_of = parse_date(state["as_of_date"] if state else as_of_date or today().isoformat())
    if as_of > today() + timedelta(days=1): raise CaseInputError("Дата разбора не может быть в будущем")
    for key in ("dismissal_date", "order_received_date", "notice_date", "change_notice_date"):
        if key == "dismissal_date" and answers.get("dismissal_stage") == "notified": continue
        if answers.get(key) and parse_date(answers[key]) > as_of: raise CaseInputError("Дата произошедшего события не может быть в будущем")
    outside = answers.get("jurisdiction") == "other"
    question = next((q for q in qs if q.field not in answers), None) if not outside else None
    confirmed = not question and not outside and (confirm or bool(state and state.get("confirmed") and not patch))
    return {"version": 1, "scenario": scenario, "description": description[:4000], "as_of_date": as_of.isoformat(), "answers": answers,
            "confirmed": confirmed, "status": "outside_scope" if outside else "collecting" if question else "complete" if confirmed else "review",
            "question": question.json() if question else None, "fields": [q.json() for q in qs],
            "progress": {"answered": len(answers), "total": len(qs)},
            "summary": [{"field": q.field, "label": q.label, "value": display(q, answers[q.field])} for q in qs if q.field in answers],
            "notices": [], "sources": []}
