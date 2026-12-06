from datetime import datetime, timezone

from app.domain.cases.salary_delay import CaseInputError
from app.domain.cases.work import collect, SCENARIOS
from app.domain.letters import validate_details


def blank_work_letter(scenario, template):
    title = "Обращение по вопросу увольнения" if scenario == "dismissal_dispute" else "Обращение по условиям и учёту рабочего времени"
    recipient = "Наименование работодателя" if template == "employer" else "Наименование территориальной инспекции труда"
    return (f"Кому: {recipient} ____________________\nАдрес: ____________________\nОт: ФИО ____________________\n"
            f"Почтовый адрес: ____________________\n\n{title}\n\nРаботодатель и адрес: ____________________\n"
            "Обстоятельства и даты: ____________________\nДокументы и подтверждения: ____________________\n\n"
            "Прошу проверить изложенные обстоятельства в пределах компетенции, предоставить относящиеся к моей работе документы и письменный ответ.\n"
            "Дополнительные требования: ____________________\nПриложения: ____________________\nДата: ____________________\nПодпись: ____________________")


class WorkLetterService:
    def __init__(self, analysis): self.analysis = analysis

    def draft(self, state, details, template):
        case = collect(state)
        result = self.analysis.analyze(state)
        if not result["can_prepare_letter"]: raise CaseInputError("Сначала уточните сведения и получите предварительный разбор ситуации")
        details, day = validate_details(details, template)
        employer = details["employer_name"]
        recipient = employer if template == "employer" else details["inspectorate_name"]
        title = "Обращение по вопросу увольнения" if case["scenario"] == "dismissal_dispute" else "Обращение по условиям и учёту рабочего времени"
        lines = ["Кому: " + recipient]
        if template == "employer": lines.append("Адрес: " + details["employer_address"])
        lines += ["От: " + details["applicant_name"], "Почтовый адрес: " + details["applicant_address"]]
        if details["applicant_contact"]: lines.append("Контакт: " + details["applicant_contact"])
        lines += ["", title, "", "Я состою или состоял(а) в трудовых отношениях с работодателем " + employer + ".",
                  "Адрес работодателя: " + details["employer_address"] + ".", "", "Обстоятельства по моим сведениям:"]
        for row in case["summary"]:
            if row["field"] not in {"jurisdiction", "employment_type", "dismissal_goal", "work_goal", "case_documents"} and case["answers"].get(row["field"]) is not None:
                lines.append(row["label"] + ": " + row["value"] + ".")
        if details["additional_facts"]: lines += ["", details["additional_facts"]]
        lines += ["", "Прошу:"]
        if template == "employer":
            lines.append("1. Предоставить надлежащим образом заверенные копии документов, связанных с моей работой и изложенными обстоятельствами (статья 62 ТК РФ).")
            if case["scenario"] == "dismissal_dispute":
                if case["answers"].get("dismissal_stage") == "dismissed":
                    lines.append("2. Предоставить письменное разъяснение основания и процедуры прекращения трудового договора, копии приказа и относящихся к нему документов.")
                else:
                    lines.append("2. Разъяснить основание предложенного или планируемого увольнения и предоставить относящиеся к нему документы при их наличии.")
            else:
                kind = case["answers"].get("issue_kind")
                if kind == "terms":
                    lines.append("2. Разъяснить правовое основание указанного спорного условия трудового договора.")
                elif kind == "conditions":
                    lines.append("2. Разъяснить основания изменения условий работы и предоставить относящиеся к нему соглашения, уведомления и иные документы.")
                else:
                    lines.append("2. Разъяснить основания дополнительной работы, предоставить относящиеся к ней документы о графике, учёте рабочего времени и начислениях.")
                    if kind == "both": lines.append("Также прошу разъяснить основания изменения условий работы и предоставить относящиеся к нему документы.")
            lines.append("3. Проверить изложенные обстоятельства и при подтверждении нарушений принять меры к их устранению.")
        else:
            lines.append("Проверить соблюдение трудового законодательства по изложенным обстоятельствам и при наличии оснований принять меры в пределах компетенции государственной инспекции труда.")
        lines += ["", "Ответ прошу направить по почтовому адресу: " + details["applicant_address"] + "."]
        if details["attachments"]: lines += ["", "Приложения", details["attachments"]]
        lines += ["", "Дата: " + day.strftime("%d.%m.%Y"), "Подпись: ____________________ / " + details["applicant_name"] + " /"]
        text = "\n".join(lines)
        if len(text) > 30000: raise CaseInputError("Обращение получилось слишком длинным — сократите дополнительные сведения")
        warnings = ["Файл не отправляет обращение автоматически — для бумажной подачи поставьте подпись", "Указанные приложения нужно приложить самостоятельно"]
        if case["scenario"] == "dismissal_dispute": warnings.append("Этот текст не является иском о восстановлении на работе и не заменяет обращение в суд")
        return {"title": title, "text": text, "missing": [], "warnings": warnings, "sources": result["sources"],
                "template_version": "employment-letters-v1", "created_at": datetime.now(timezone.utc)}
