"""Example: well-typed Python module."""
from typing import List, Optional


def greet(name: str) -> str:
    """Greet someone."""
    return f"Hello, {name}!"


def add(a: int, b: int) -> int:
    return a + b


def find_user(user_id: int) -> Optional[str]:
    """Find a user by ID."""
    users = {1: "Alice", 2: "Bob"}
    return users.get(user_id)


class Config:
    """Well-typed config class."""
    name: str
    debug: bool = False
    max_retries: int = 3

    def __init__(self, name: str, debug: bool = False) -> None:
        self.name = name
        self.debug = debug

    def validate(self) -> bool:
        return len(self.name) > 0

    def get_retries(self) -> int:
        return self.max_retries


result: int = add(1, 2)
message: str = greet("World")
