"""Structured, actionable missing inputs; the rules remain the calculation authority."""


def requirements(case, options, result):
    answers = case["answers"]
    items = []
    def add(key, title, description, kind="case_field", field=None):
        if not any(item["id"] == key for item in items):
            items.append({"id": key, "title": title, "description": description, "kind": kind, "field": field, "required": True})
    def fact(field, title, description): add(field, title, description, field=field)
    if not case["confirmed"]:
        if case["question"]:
            q = case["question"]
            fact(q["field"], q["label"], q["prompt"])
        else:
            add("confirmation", "Подтвердите сведения", "Проверьте данные выплаты перед расчётом.", "confirmation")
    if answers.get("jurisdiction") != "russia":
        fact("jurisdiction", "Страна работы", "Для расчёта по ТК РФ нужно уточнить место работы.")
    if answers.get("employment_type") != "employment":
        fact("employment_type", "Оформление работы", "Для ГПХ и неоформленной работы нужен отдельный разбор применимости трудовых норм.")
    if result["status"] == "outside_scope":
        return items
    if any(f["id"] == "edition" and f["status"] == "attention" for f in result["findings"]):
        add("reference", "Нет проверенных правил для этой даты", "Нужно обновить справочник правил; менять реальные даты ради расчёта не следует.", "reference")
    if result["status"] in {"needs_review", "needs_confirmation"}:
        return items
    if not answers.get("payment_type"):
        fact("payment_type", "Вид выплаты", "Выберите зарплату/аванс или расчёт при увольнении.")
    if answers.get("payment_type") == "salary":
        if not answers.get("due_date"):
            fact("due_date", "Дата выплаты", "Когда деньги должны были поступить по установленному сроку?")
        elif answers.get("due_source") not in {"contract", "rules"}:
            fact("due_source", "Основание срока", "Уточните, где установлен срок выплаты.")
        elif options["deadline_mode"] == "unverified":
            add("deadline", "Дата выплаты зарплаты", "Уточните дату, когда зарплата должна была поступить: это нужно для подсчёта дней задержки.", "deadline")
    elif answers.get("payment_type") == "settlement":
        for field, title in (("dismissal_date", "Дата увольнения"), ("worked_last_day", "Работа в день увольнения")):
            if not answers.get(field): fact(field, title, "Уточните обстоятельство для определения срока расчёта.")
        if answers.get("worked_last_day") == "no":
            if answers.get("settlement_requested") != "yes": fact("settlement_requested", "Требование о расчёте", "Предъявляли ли вы требование о расчёте?")
            elif not answers.get("settlement_request_date"): fact("settlement_request_date", "Дата требования", "Когда вы предъявили требование о расчёте?")
        if result["deadline"]["date"] is None:
            if answers.get("settlement_request_date") and answers.get("dismissal_date") and answers["settlement_request_date"] < answers["dismissal_date"]:
                fact("settlement_request_date", "Дата требования", "Дата требования раньше увольнения. Проверьте введённые даты.")
            elif not items:
                add("deadline", "Проверка срока расчёта", "Сверьте срок по статье 140 ТК РФ и графику работодателя. Если есть противоречие, потребуется отдельная правовая проверка.", "deadline", "due_date")
    if not answers.get("payment_status"):
        fact("payment_status", "Полученные выплаты", "Какая часть суммы уже поступила?")
    if not answers.get("expected_amount") and (result["deadline"]["delay_days"] != 0 or answers.get("payment_status") == "partial"):
        fact("expected_amount", "Сумма к получению", "Укажите сумму после удержаний.")
    elif options["amount_basis"] != "accrued" and result["deadline"]["delay_days"] != 0:
        add("amount_basis", "Начисление суммы", "Работодатель уже начислил указанную сумму к получению?", "amount_basis")
    if answers.get("payment_status") in {"partial", "full"}:
        if not answers.get("received_amount"): fact("received_amount", "Полученная сумма", "Сколько всего поступило по этой выплате?")
        if not answers.get("last_payment_date"): fact("last_payment_date", "Дата последней выплаты", "Когда поступила последняя часть суммы?")
        if not options["payment_history_complete"] and result["deadline"]["delay_days"] != 0:
            add("payments", "История поступлений", "Добавьте каждую выплату с датой и суммой.", "payments")
    return items
