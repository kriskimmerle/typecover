"""Example: poorly-typed Python module."""


def greet(name):
    """Greet someone."""
    return f"Hello, {name}!"


def add(a, b):
    return a + b


def find_user(user_id):
    """Find a user by ID."""
    users = {1: "Alice", 2: "Bob"}
    return users.get(user_id)


def process_data(data, options=None, verbose=False):
    """Process some data."""
    result = []
    for item in data:
        if verbose:
            print(f"Processing {item}")
        result.append(item * 2)
    return result


class Config:
    """Untyped config class."""
    name = "default"
    debug = False
    max_retries = 3

    def __init__(self, name, debug=False):
        self.name = name
        self.debug = debug

    def validate(self):
        return len(self.name) > 0

    def get_retries(self):
        return self.max_retries


result = add(1, 2)
message = greet("World")
counter = 0
