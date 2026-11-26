import re
from collections import deque
from collections.abc import Container, Iterable, Iterator, Mapping
from dataclasses import dataclass

from ledgerpower.pac import clean

MAX_EXPRESSION = 2000
MAX_DEPTH = 20
MAX_ACTIONS = 200
MAX_TEXT = 100_000
MAX_RUN_TEXT = 1_000_000
MAX_DIGITS = 15
START = re.compile(r"@[A-Za-z]")
TOKEN = re.compile(
    r" *(?:(?P<name>[A-Za-z]+)|(?P<text>'(?:[^']|'')*')"
    r"|(?P<number>-?[0-9]+)|(?P<symbol>\?\[|[(),\]]))"
)
FUNCTIONS: dict[str, tuple[int, int | None]] = {
    "if": (3, 3),
    "equals": (2, 2),
    "greaterOrEquals": (2, 2),
    "or": (2, None),
    "toLower": (1, 1),
    "coalesce": (1, None),
    "concat": (1, None),
    "parameters": (1, 1),
    "actions": (1, 1),
    "outputs": (1, 1),
    "triggerOutputs": (0, 0),
}
NAMED = ("parameters", "actions", "outputs")
TRIGGER_TYPE = "OpenApiConnectionWebhook"
ACTION_TYPES = ("OpenApiConnection", "OpenApiConnectionWebhook", "Compose")
DEFINITION_KEYS = {"$schema", "contentVersion", "parameters", "triggers", "actions"}
TRIGGER_KEYS = {"type", "inputs", "conditions", "metadata"}
ACTION_KEYS = {"type", "inputs", "runAfter", "limit", "metadata"}
AFTER = ("Succeeded", "Failed", "Skipped", "TimedOut")
RESULTS = ("Succeeded", "Failed", "TimedOut")
BRACE = "text with @{ is not supported"
LITERALS = (
    ("address", re.compile(r"://|[Ww][Ww][Ww]\.")),
    (
        "id",
        re.compile(
            r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
            r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
        ),
    ),
    ("email", re.compile(r"[^\s@'(),]@[^\s@'(),.]+\.\w")),
)


class FlowError(Exception):
    pass


def shown(text: str) -> str:
    if any(pattern.search(text) for _, pattern in LITERALS):
        return "(hidden)"
    return clean(text)


class TextTotal:
    def __init__(self) -> None:
        self.used = 0

    def add(self, value: object) -> None:
        if not isinstance(value, str):
            return
        if self.used + len(value) > MAX_RUN_TEXT:
            raise FlowError(
                f"the text results of a run have at most {MAX_RUN_TEXT} characters"
            )
        self.used += len(value)


@dataclass(frozen=True)
class Call:
    name: str
    args: tuple["Call | str | int", ...]
    keys: tuple[str | int, ...]


@dataclass(frozen=True)
class ActionResult:
    status: str
    body: Mapping[str, object]


@dataclass(frozen=True)
class Step:
    name: str
    status: str
    inputs: object
    outputs: object
    error: str


@dataclass(frozen=True)
class RunTrace:
    fired: bool
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Plan:
    parameters: dict[str, object]
    conditions: list[str]
    actions: dict[str, Mapping[str, object]]
    after: dict[str, Mapping[str, list[str]]]
    order: list[str]


def tokenize(text: str) -> list[tuple[str, str]]:
    tokens = []
    position = 1
    while position < len(text):
        found = TOKEN.match(text, position)
        if found is None or found.lastgroup is None:
            raise FlowError(f"unexpected text at position {position}")
        tokens.append((found.lastgroup, found.group(found.lastgroup)))
        position = found.end()
    return tokens


class Parser:
    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.tokens = deque(tokens)

    def peek(self) -> tuple[str, str]:
        return self.tokens[0] if self.tokens else ("end", "")

    def take(self, symbol: str) -> bool:
        if self.peek() == ("symbol", symbol):
            self.tokens.popleft()
            return True
        return False

    def number(self, text: str) -> int:
        if len(text.lstrip("-")) > MAX_DIGITS:
            raise FlowError(f"a number has at most {MAX_DIGITS} digits")
        return int(text)

    def value(self, depth: int) -> Call | str | int:
        kind, text = self.peek()
        if kind == "name":
            return self.call(depth + 1)
        if kind == "text":
            self.tokens.popleft()
            return text[1:-1].replace("''", "'")
        if kind == "number":
            self.tokens.popleft()
            return self.number(text)
        raise FlowError("expected a value")

    def call(self, depth: int) -> Call:
        if depth > MAX_DEPTH:
            raise FlowError(f"calls nest at most {MAX_DEPTH} deep")
        name = self.tokens.popleft()[1]
        if not self.take("("):
            raise FlowError(f"expected ( after {shown(name)}")
        if name not in FUNCTIONS:
            raise FlowError(f"function {shown(name)} is not supported")
        args: list[Call | str | int] = []
        if not self.take(")"):
            args.append(self.value(depth))
            while self.take(","):
                args.append(self.value(depth))
            if not self.take(")"):
                raise FlowError("expected , or )")
        check_arguments(name, args)
        keys: list[str | int] = []
        while self.take("?["):
            keys.append(self.key())
            if not self.take("]"):
                raise FlowError("expected ]")
        return Call(name, tuple(args), tuple(keys))

    def key(self) -> str | int:
        kind, text = self.peek()
        if kind == "text":
            self.tokens.popleft()
            return text[1:-1].replace("''", "'")
        if kind == "number" and not text.startswith("-"):
            self.tokens.popleft()
            return self.number(text)
        raise FlowError("an index is a whole number from 0 or a quoted key")


def check_arguments(name: str, args: list[Call | str | int]) -> None:
    low, high = FUNCTIONS[name]
    if name in NAMED and not (len(args) == 1 and isinstance(args[0], str)):
        raise FlowError(f"{name} takes one quoted name")
    if len(args) < low or (high is not None and len(args) > high):
        wanted = f"{low}" if high is not None else f"at least {low}"
        raise FlowError(f"{name} takes {wanted} arguments, not {len(args)}")


def parse(expression: str) -> Call:
    if len(expression) > MAX_EXPRESSION:
        raise FlowError(f"an expression has at most {MAX_EXPRESSION} characters")
    if START.match(expression) is None:
        raise FlowError("an expression starts with @ and a function name")
    if "@{" in expression:
        raise FlowError(BRACE)
    parser = Parser(tokenize(expression))
    result = parser.call(1)
    if parser.tokens:
        raise FlowError("unexpected text after the expression")
    return result


def calls(top: Call) -> Iterator[Call]:
    stack = [top]
    while stack:
        item = stack.pop()
        yield item
        stack.extend(a for a in reversed(item.args) if isinstance(a, Call))


def reference_error(
    top: Call, parameters: Container[str], earlier: Container[str]
) -> str | None:
    for item in calls(top):
        if item.name not in NAMED:
            continue
        name = str(item.args[0])
        if item.name == "parameters":
            if name not in parameters:
                return f"no parameter named {shown(name)}"
        elif name not in earlier:
            return f"no earlier action named {shown(name)}"
    return None


def read_key(value: object, key: str | int) -> object:
    if isinstance(key, int):
        if value is None:
            return None
        if isinstance(value, list) and key < len(value):
            return value[key]
        raise FlowError(f"cannot read item {key} of this value")
    for part in key.split("/"):
        if value is None:
            return None
        if not isinstance(value, Mapping):
            raise FlowError(f"cannot read key {shown(part)} of this value")
        value = value.get(part)
    return value


def is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def equal(first: object, second: object) -> bool:
    for value in (first, second):
        if not (value is None or isinstance(value, bool | int | float | str)):
            raise FlowError("equals needs simple values")
    if is_number(first) and is_number(second):
        return first == second
    return type(first) is type(second) and first == second


def entry(scope: Mapping[str, object], section: str, name: str) -> object:
    found = scope.get(section)
    if isinstance(found, Mapping) and name in found:
        return found[name]
    kind = "parameter" if section == "parameters" else "finished action"
    raise FlowError(f"no {kind} named {shown(name)}")


def apply(name: str, args: list[object], scope: Mapping[str, object]) -> object:
    if name == "triggerOutputs":
        return scope.get("trigger")
    if name == "parameters":
        return entry(scope, "parameters", str(args[0]))
    if name == "actions":
        return entry(scope, "actions", str(args[0]))
    if name == "outputs":
        found = entry(scope, "actions", str(args[0]))
        return read_key(found, "outputs")
    if name == "if":
        if not isinstance(args[0], bool):
            raise FlowError("if needs true or false first")
        return args[1] if args[0] else args[2]
    if name == "equals":
        return equal(args[0], args[1])
    if name == "greaterOrEquals":
        first, second = args
        if (
            isinstance(first, bool)
            or isinstance(second, bool)
            or not isinstance(first, int | float)
            or not isinstance(second, int | float)
        ):
            raise FlowError("greaterOrEquals needs two numbers")
        return first >= second
    if name == "or":
        if not all(isinstance(a, bool) for a in args):
            raise FlowError("or needs true or false values")
        return any(a is True for a in args)
    if name == "toLower":
        if not isinstance(args[0], str):
            raise FlowError("toLower needs text")
        lowered = "".join(char.lower() for char in args[0])
        if len(lowered) > MAX_TEXT:
            raise FlowError(f"a toLower result has at most {MAX_TEXT} characters")
        return lowered
    if name == "coalesce":
        return next((a for a in args if a is not None), None)
    texts = [a for a in args if isinstance(a, str)]
    if len(texts) != len(args):
        raise FlowError("concat needs text values")
    if sum(len(t) for t in texts) > MAX_TEXT:
        raise FlowError(f"a concat result has at most {MAX_TEXT} characters")
    return "".join(texts)


def value_of(item: Call, scope: Mapping[str, object]) -> object:
    args = [value_of(a, scope) if isinstance(a, Call) else a for a in item.args]
    result = apply(item.name, args, scope)
    for key in item.keys:
        result = read_key(result, key)
    return result


def evaluate(expression: str, scope: Mapping[str, object]) -> object:
    return value_of(parse(expression), scope)


def topological(after: Mapping[str, Iterable[str]]) -> list[str]:
    waiting = {name: {d for d in deps if d in after} for name, deps in after.items()}
    followers: dict[str, list[str]] = {name: [] for name in after}
    for name, deps in waiting.items():
        for dep in deps:
            followers[dep].append(name)
    ready = deque(name for name, deps in waiting.items() if not deps)
    order = []
    while ready:
        name = ready.popleft()
        order.append(name)
        for follower in followers[name]:
            waiting[follower].discard(name)
            if not waiting[follower]:
                ready.append(follower)
    return order


def earlier_actions(
    after: Mapping[str, Iterable[str]], order: list[str]
) -> dict[str, set[str]]:
    earlier: dict[str, set[str]] = {}
    for name in order:
        found: set[str] = set()
        for dep in after[name]:
            if dep in earlier:
                found |= earlier[dep]
                found.add(dep)
        earlier[name] = found
    return earlier


def nested_items(value: object) -> Iterator[tuple[bool, object]]:
    stack: list[tuple[int, object]] = [(0, value)]
    while stack:
        depth, item = stack.pop()
        if depth > MAX_DEPTH:
            raise FlowError(f"inputs nest at most {MAX_DEPTH} deep")
        if isinstance(item, Mapping):
            for key, child in item.items():
                yield True, key
                stack.append((depth + 1, child))
        elif isinstance(item, list):
            stack.extend((depth + 1, child) for child in item)
        else:
            yield False, item


def check_inputs(
    value: object, parameters: Container[str], earlier: Container[str]
) -> None:
    for is_key, item in nested_items(value):
        if is_key:
            if not isinstance(item, str):
                raise FlowError("a key is not text")
            if item.startswith("@") or "@{" in item:
                raise FlowError("a key must not start with @")
        elif isinstance(item, str):
            if "@{" in item:
                raise FlowError(BRACE)
            if item.startswith("@"):
                check_expression(item, parameters, earlier)


def check_expression(
    text: str, parameters: Container[str], earlier: Container[str]
) -> None:
    problem = reference_error(parse(text), parameters, earlier)
    if problem is not None:
        raise FlowError(problem)


def load_parameters(definition: Mapping[str, object]) -> dict[str, object]:
    parameters = definition.get("parameters", {})
    if not isinstance(parameters, Mapping):
        raise FlowError("parameters are not an object")
    values = {}
    for name, item in parameters.items():
        if not isinstance(item, Mapping):
            raise FlowError(f"parameter {shown(str(name))} is not an object")
        for _, text in nested_items(item.get("defaultValue")):
            if isinstance(text, str) and "@{" in text:
                raise FlowError(BRACE)
        values[name] = item.get("defaultValue")
    return values


def load_trigger(definition: Mapping[str, object]) -> tuple[object, list[str]]:
    triggers = definition.get("triggers")
    if not isinstance(triggers, Mapping) or len(triggers) != 1:
        raise FlowError("exactly one trigger is needed")
    trigger = next(iter(triggers.values()))
    if not isinstance(trigger, Mapping) or trigger.get("type") != TRIGGER_TYPE:
        raise FlowError("the trigger type is not supported")
    if not set(trigger) <= TRIGGER_KEYS:
        raise FlowError("the trigger has unsupported keys")
    inputs = trigger.get("inputs")
    if not isinstance(inputs, Mapping):
        raise FlowError("the trigger has no inputs object")
    conditions = trigger.get("conditions", [])
    if not isinstance(conditions, list):
        raise FlowError("conditions are not a list")
    texts = []
    for item in conditions:
        text = item.get("expression") if isinstance(item, Mapping) else None
        if not isinstance(text, str) or len(item) != 1:
            raise FlowError("a condition is not one expression")
        texts.append(text)
    return inputs, texts


def load_action(
    name: str, item: object, names: Container[str]
) -> tuple[Mapping[str, object], Mapping[str, list[str]]]:
    label = f"action {shown(name)}"
    if not isinstance(item, Mapping):
        raise FlowError(f"{label} is not an object")
    kind = item.get("type")
    if not isinstance(kind, str) or kind not in ACTION_TYPES:
        raise FlowError(f"{label} has an unsupported type")
    if not set(item) <= ACTION_KEYS:
        raise FlowError(f"{label} has unsupported keys")
    if "inputs" not in item:
        raise FlowError(f"{label} has no inputs")
    inputs = item["inputs"]
    if kind != "Compose" and not (
        isinstance(inputs, Mapping) and isinstance(inputs.get("parameters"), Mapping)
    ):
        raise FlowError(f"{label} has no parameters object")
    after = item.get("runAfter")
    if not isinstance(after, Mapping):
        raise FlowError(f"{label} has no runAfter object")
    for target, statuses in after.items():
        if not (
            isinstance(statuses, list)
            and statuses
            and all(s in AFTER for s in statuses)
        ):
            raise FlowError(f"{label} has a bad runAfter list")
        if target not in names:
            raise FlowError(f"{label} runs after a missing action")
    return item, after


def load_plan(definition: object) -> Plan:
    if not isinstance(definition, Mapping):
        raise FlowError("the definition is not an object")
    if not set(definition) <= DEFINITION_KEYS:
        raise FlowError("definition has unsupported keys")
    parameters = load_parameters(definition)
    trigger_inputs, conditions = load_trigger(definition)
    found = definition.get("actions")
    if not isinstance(found, Mapping) or not found:
        raise FlowError("actions are missing")
    if len(found) > MAX_ACTIONS:
        raise FlowError(f"at most {MAX_ACTIONS} actions are supported")
    actions: dict[str, Mapping[str, object]] = {}
    after: dict[str, Mapping[str, list[str]]] = {}
    for name, item in found.items():
        actions[name], after[name] = load_action(str(name), item, found)
    order = topological(after)
    if len(order) != len(actions):
        raise FlowError("the runAfter links hold a cycle")
    check_inputs(trigger_inputs, parameters, ())
    for text in conditions:
        check_expression(text, parameters, ())
    earlier = earlier_actions(after, order)
    for name, item in actions.items():
        check_inputs(item["inputs"], parameters, earlier[name])
    return Plan(parameters, conditions, actions, after, order)


def resolve(value: object, scope: Mapping[str, object], total: TextTotal) -> object:
    if isinstance(value, Mapping):
        return {key: resolve(item, scope, total) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve(item, scope, total) for item in value]
    if isinstance(value, str) and value.startswith("@"):
        result = evaluate(value, scope)
        total.add(result)
        return result
    return value


def run_step(
    name: str,
    action: Mapping[str, object],
    scope: Mapping[str, object],
    result: ActionResult,
    total: TextTotal,
) -> Step:
    try:
        inputs = resolve(action["inputs"], scope, total)
    except FlowError as error:
        return Step(name, "Failed", None, None, str(error))
    if action["type"] == "Compose":
        return Step(name, "Succeeded", inputs, inputs, "")
    return Step(name, result.status, inputs, {"body": result.body}, "")


def run(
    definition: Mapping[str, object],
    trigger_body: Mapping[str, object],
    action_results: Mapping[str, ActionResult],
) -> RunTrace:
    plan = load_plan(definition)
    for name, result in action_results.items():
        if name not in plan.actions or plan.actions[name]["type"] == "Compose":
            raise FlowError(f"no connector action named {shown(name)}")
        if result.status not in RESULTS:
            raise FlowError("a result status is not supported")
    finished: dict[str, dict[str, object]] = {}
    scope: dict[str, object] = {
        "parameters": plan.parameters,
        "trigger": {"body": trigger_body},
        "actions": finished,
    }
    holds = [evaluate(text, scope) for text in plan.conditions]
    if not all(isinstance(value, bool) for value in holds):
        raise FlowError("a trigger condition is not true or false")
    if not all(holds):
        return RunTrace(False, ())
    steps = []
    total = TextTotal()
    for name in plan.order:
        action = plan.actions[name]
        ready = all(
            finished[target]["status"] in statuses
            for target, statuses in plan.after[name].items()
        )
        if ready:
            default = ActionResult("Succeeded", {})
            result = action_results.get(name, default)
            step = run_step(name, action, scope, result, total)
        else:
            step = Step(name, "Skipped", None, None, "")
        finished[name] = {"status": step.status, "outputs": step.outputs}
        steps.append(step)
    return RunTrace(True, tuple(steps))
