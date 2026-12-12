import re

TOKEN = re.compile(r'\s*(?:("(?:[^"]|"")*")|((?:\w+)?\[[^\]]+\])|(\w+)|(&&|\|\||<>|>=|<=|[=<>&(){},]))')
COMPARISONS = ("=", "<>", ">=", "<=", "<", ">")


def tokenize(text):
    tokens, position = [], 0
    text = text.strip()
    while position < len(text):
        match = TOKEN.match(text, position)
        if match is None:
            raise SyntaxError(f"cannot read DAX at: {text[position:position + 40]!r}")
        tokens.append(match.group().strip())
        position = match.end()
    return tokens


class Parser:
    def __init__(self, text):
        self.tokens = tokenize(text)
        self.position = 0

    def peek(self):
        return self.tokens[self.position] if self.position < len(self.tokens) else None

    def take(self, expected=None):
        token = self.peek()
        if token is None or (expected and token != expected):
            raise SyntaxError(f"expected {expected}, got {token}")
        self.position += 1
        return token

    def parse(self):
        tree = self.expression()
        if self.peek() is not None:
            raise SyntaxError(f"unexpected {self.peek()}")
        return tree

    def expression(self):
        if self.peek() != "VAR":
            return self.binary("||")
        bindings = []
        while self.peek() == "VAR":
            self.take()
            name = self.take()
            self.take("=")
            bindings.append((name, self.expression()))
        self.take("RETURN")
        return ("let", bindings, self.expression())

    def binary(self, operator):
        parse_operand = {"||": lambda: self.binary("&&"), "&&": self.negation}[operator]
        operands = [parse_operand()]
        while self.peek() == operator:
            self.take()
            operands.append(parse_operand())
        return (operator, operands) if len(operands) > 1 else operands[0]

    def negation(self):
        if self.peek() == "NOT":
            self.take()
            return ("not", self.negation())
        return self.comparison()

    def comparison(self):
        left = self.concatenation()
        if self.peek() in COMPARISONS:
            return (self.take(), left, self.concatenation())
        if self.peek() == "IN":
            self.take()
            return ("in", left, self.primary())
        return left

    def concatenation(self):
        left = self.primary()
        while self.peek() == "&":
            self.take()
            left = ("&", left, self.primary())
        return left

    def arguments(self, closing):
        items = []
        while self.peek() != closing:
            items.append(self.expression())
            if self.peek() == ",":
                self.take()
        self.take(closing)
        return items

    def primary(self):
        token = self.take()
        if token == "(":
            inner = self.expression()
            self.take(")")
            return inner
        if token == "{":
            return ("set", self.arguments("}"))
        if token.startswith('"'):
            return ("value", token[1:-1].replace('""', '"'))
        if token.isdigit():
            return ("value", int(token))
        if token.endswith("]"):
            return ("column", token)
        if self.peek() == "(":
            self.take()
            return ("call", token, self.arguments(")"))
        return ("name", token)


def fold(value):
    return value.lower() if isinstance(value, str) else value


def compare(operator, left, right):
    left, right = fold(left if left is not None else ""), fold(right if right is not None else "")
    return {
        "=": left == right, "<>": left != right, ">=": left >= right,
        "<=": left <= right, "<": left < right, ">": left > right,
    }[operator]


def wildcard_search(find, within, start, not_found):
    pattern = re.sub(
        r"~([~?*])|([*])|([?])|(.)",
        lambda m: re.escape(m[1]) if m[1] else ".*" if m[2] else "." if m[3] else re.escape(m[4]),
        find,
        flags=re.DOTALL,
    )
    match = re.compile(pattern, re.IGNORECASE | re.DOTALL).search(within, start - 1)
    return match.start() + 1 if match else not_found


class Evaluator:
    def __init__(self, tables, upn):
        self.tables = tables
        self.upn = upn

    def run(self, text, row=None):
        return self.evaluate(Parser(text).parse(), {}, row or {})

    def evaluate(self, tree, names, row):
        kind = tree[0]
        if kind == "let":
            for name, expression in tree[1]:
                names = {**names, name: self.evaluate(expression, names, row)}
            return self.evaluate(tree[2], names, row)
        if kind == "||":
            return any(self.evaluate(item, names, row) for item in tree[1])
        if kind == "&&":
            return all(self.evaluate(item, names, row) for item in tree[1])
        if kind == "not":
            return not self.evaluate(tree[1], names, row)
        if kind in COMPARISONS:
            return compare(kind, self.evaluate(tree[1], names, row), self.evaluate(tree[2], names, row))
        if kind == "in":
            value = self.evaluate(tree[1], names, row)
            options = self.evaluate(tree[2], names, row)
            values = [next(iter(item.values())) if isinstance(item, dict) else item for item in options]
            return any(compare("=", value, option) for option in values)
        if kind == "&":
            return "".join(str(self.evaluate(item, names, row) or "") for item in tree[1:])
        if kind == "set":
            return [self.evaluate(item, names, row) for item in tree[1]]
        if kind == "value":
            return tree[1]
        if kind == "column":
            return row[tree[1]]
        if kind == "name":
            return names[tree[1]] if tree[1] in names else self.tables[tree[1]]
        return getattr(self, f"call_{tree[1].lower()}")(tree[2], names, row)

    def call_true(self, arguments, names, row):
        return True

    def call_userprincipalname(self, arguments, names, row):
        return self.upn

    def call_all(self, arguments, names, row):
        return self.evaluate(arguments[0], names, row)

    def call_filter(self, arguments, names, row):
        rows = self.evaluate(arguments[0], names, row)
        return [item for item in rows if self.evaluate(arguments[1], names, {**row, **item})]

    def call_selectcolumns(self, arguments, names, row):
        source = self.evaluate(arguments[0], names, row)
        pairs = list(zip(arguments[1::2], arguments[2::2]))
        return [
            {f"[{name[1]}]": self.evaluate(expression, names, {**row, **item}) for name, expression in pairs}
            for item in source
        ]

    def call_distinct(self, arguments, names, row):
        rows = self.evaluate(arguments[0], names, row)
        return [dict(items) for items in dict.fromkeys(tuple(item.items()) for item in rows)]

    def call_isempty(self, arguments, names, row):
        return not self.evaluate(arguments[0], names, row)

    def call_isblank(self, arguments, names, row):
        return self.evaluate(arguments[0], names, row) is None

    def call_substitute(self, arguments, names, row):
        text, old, new = (self.evaluate(item, names, row) or "" for item in arguments)
        return text.replace(old, new)

    def call_search(self, arguments, names, row):
        return wildcard_search(*(self.evaluate(item, names, row) for item in arguments))
