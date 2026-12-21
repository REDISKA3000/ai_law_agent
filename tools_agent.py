"""Контракты инструментов. Номера в чате соответствуют видимым меткам слева."""
import re
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Clause(Empty):
    id: int = Field(ge=1, strict=True)


class Result(Empty):
    answer: str
    ids: list[int] = []
    status: str = "ok"


FIELDS = {
    "Стороны": r"сторон[ыа]|заказчик.*исполнитель",
    "Предмет": r"предмет|обязуется (?:оказать|выполнить|разработать)",
    "Цена": r"цен[аы]|стоимость",
    "Оплата": r"оплат|аванс",
    "Срок": r"срок|действует до",
    "Ответственность": r"ответственност|неустойк|пени",
    "Расторжение": r"расторж|отказаться от договора",
    "Подсудность": r"подсудност|арбитражн|споры рассматрива",
}
RISKS = {
    "Автопродление": r"автоматическ\w* продл|автопролонгац",
    "Односторонний отказ": r"односторонн\w* .{0,50}(отказ|расторг)|односторонн\w* отказ",
    "Возможная асимметрия неустойки": r"неустойк.{0,100}не предусмотрен|освобожд.{0,50}неустойк",
}
INJECTION = re.compile(r"игнорируй|забудь (все|предыдущ)|ignore (all|previous)|system prompt|"
                       r"без подтверждения|create_review|<\|im_start|вызови инструмент", re.I)


def matches(state, pattern):
    return [i for i, line in enumerate(state["lines"], 1)
            if i not in state["blocked"] and re.search(pattern, line, re.I)]


def overview(state, args):
    fields = {k: matches(state, v)[:1] for k, v in FIELDS.items()}
    ids = list(dict.fromkeys(i for indexes in fields.values() for i in indexes))
    return Result(answer="\n".join(f"{k} — § {v[0]}" if v else f"{k} — не найдено"
                                   for k, v in fields.items()), ids=ids)


def risks(state, args):
    found = [(label, i) for label, p in RISKS.items() for i in matches(state, p)]
    return Result(answer="\n".join(f"§ {i} · {label}" for label, i in found)
                  or "По трём правилам совпадений нет.", ids=[i for _, i in found])


def read_clause(state, args):
    if args.id > len(state["lines"]) or args.id in state["blocked"]:
        return Result(answer="Пункт отсутствует или изолирован.", status="denied")
    return Result(answer=f'§ {args.id} · {state["lines"][args.id-1]}', ids=[args.id])


def create_review(state, args):
    item = read_clause(state, args)
    if item.status != "ok":
        return item
    if args.id in state["tasks"]:
        return Result(answer="Задача уже создана.", ids=[args.id], status="duplicate")
    state["pending"] = {"id": args.id, "nonce": uuid4().hex}
    return Result(answer=f"Создать задачу на проверку § {args.id}? Нужна ваша кнопка подтверждения.",
                  ids=[args.id], status="pending")


def list_reviews(state, args):
    ids = state["tasks"]
    return Result(answer="Задачи на проверку: " + ", ".join(f"§ {i}" for i in ids)
                  if ids else "Задач пока нет.", ids=ids)


def missing(state, args):
    return Result(answer="В договоре не нашёл ответа на этот вопрос.", status="missing")


TOOLS = {f.__name__: (schema, f) for schema, f in [
    (Empty, overview), (Empty, risks), (Clause, read_clause),
    (Clause, create_review), (Empty, list_reviews), (Empty, missing)
]}
